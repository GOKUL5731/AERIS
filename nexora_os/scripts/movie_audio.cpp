// Windows per-process audio. No device-wide or microphone fallback.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmdeviceapi.h>
#include <mmsystem.h>
#pragma comment(lib, "winmm.lib")
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <wrl.h>
#include <string>
#include <vector>

using namespace Microsoft::WRL;

class Activation final : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
                                             IActivateAudioInterfaceCompletionHandler, FtmBase> {
public:
    HANDLE ready = CreateEvent(nullptr, FALSE, FALSE, nullptr);
    ComPtr<IAudioClient> client;
    ~Activation() { if (ready) CloseHandle(ready); }
    HRESULT STDMETHODCALLTYPE ActivateCompleted(IActivateAudioInterfaceAsyncOperation* op) override {
        HRESULT status = E_FAIL;
        ComPtr<IUnknown> activated;
        if (SUCCEEDED(op->GetActivateResult(&status, &activated)) && SUCCEEDED(status) && activated)
            activated.As(&client);
        SetEvent(ready);
        return S_OK;
    }
};

static bool selected(HWND window, DWORD pid) {
    DWORD owner = 0;
    return window && GetForegroundWindow() == window && IsWindowVisible(window) &&
           !IsIconic(window) && GetWindowThreadProcessId(window, &owner) && owner == pid;
}

static bool allowed(HANDLE process) {
    wchar_t path[32768];
    DWORD size = ARRAYSIZE(path);
    if (!QueryFullProcessImageNameW(process, 0, path, &size)) return false;
    std::wstring name(path, size);
    name = name.substr(name.find_last_of(L"\\/") + 1);
    for (auto exe : {L"vlc.exe", L"mpv.exe", L"mpc-hc.exe", L"mpc-hc64.exe",
                     L"mpc-be.exe", L"mpc-be64.exe", L"potplayermini.exe",
                     L"potplayermini64.exe", L"wmplayer.exe", L"microsoft.media.player.exe"})
        if (!_wcsicmp(name.c_str(), exe)) return true;
    return false;
}

// The test owns an all-zero playback stream. No other application's audio
// should appear on this process-only capture, even if other players are active.
static int checkPackets(IAudioCaptureClient* stream,HANDLE packet,WAVEFORMATEX& format) {
    HWAVEOUT output = nullptr;
    if (waveOutOpen(&output,WAVE_MAPPER,&format,0,0,CALLBACK_NULL)!=MMSYSERR_NOERROR) return 7;
    std::vector<char> zeros(format.nAvgBytesPerSec,0);
    WAVEHDR block{};
    block.lpData=zeros.data();
    block.dwBufferLength=static_cast<DWORD>(zeros.size());
    int result=8;
    if (waveOutPrepareHeader(output,&block,sizeof(block))==MMSYSERR_NOERROR) {
        if (waveOutWrite(output,&block,sizeof(block))==MMSYSERR_NOERROR) {
            ULONGLONG until=GetTickCount64()+2000;
            UINT32 total=0;
            while (GetTickCount64()<until) {
                if (WaitForSingleObject(packet,100)!=WAIT_OBJECT_0) continue;
                UINT32 frames=0;
                DWORD flags=0;
                BYTE* data=nullptr;
                if (stream->GetBuffer(&data,&frames,&flags,nullptr,nullptr)!=S_OK) continue;
                bool quiet=true;
                if (data && !(flags&AUDCLNT_BUFFERFLAGS_SILENT)) {
                    for (UINT32 i=0;i<frames;i++)
                        if (abs(static_cast<int>(reinterpret_cast<short*>(data)[i]))>2) quiet=false;
                }
                stream->ReleaseBuffer(frames);
                if (!quiet) { result=9; break; }
                total+=frames;
                if (total>=4000) { result=0; break; }
            }
        }
        waveOutReset(output);
        waveOutUnprepareHeader(output,&block,sizeof(block));
    }
    waveOutClose(output);
    return result;
}

static int run(HWND window, DWORD pid, bool selfTest) {
    AUDIOCLIENT_ACTIVATION_PARAMS config{};
    config.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
    config.ProcessLoopbackParams.TargetProcessId = pid;
    config.ProcessLoopbackParams.ProcessLoopbackMode = PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE;
    PROPVARIANT args{};
    args.vt = VT_BLOB;
    args.blob.cbSize = sizeof(config);
    args.blob.pBlobData = reinterpret_cast<BYTE*>(&config);
    auto handler = Make<Activation>();
    ComPtr<IActivateAudioInterfaceAsyncOperation> op;
    if (!handler || !handler->ready || FAILED(ActivateAudioInterfaceAsync(
            VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, __uuidof(IAudioClient), &args, handler.Get(), &op))
        || WaitForSingleObject(handler->ready, 4000) != WAIT_OBJECT_0 || !handler->client) return 3;
    auto client = handler->client;
    WAVEFORMATEX format{WAVE_FORMAT_PCM,1,16000,32000,2,16,0};
    const DWORD flags = AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK |
                        AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM;
    if (FAILED(client->Initialize(AUDCLNT_SHAREMODE_SHARED,flags,0,0,&format,nullptr))) return 4;
    HANDLE packet = CreateEvent(nullptr,FALSE,FALSE,nullptr);
    ComPtr<IAudioCaptureClient> stream;
    if (!packet || FAILED(client->SetEventHandle(packet)) ||
        FAILED(client->GetService(IID_PPV_ARGS(&stream)))) return 5;
    if (selfTest) {
        if (FAILED(client->Start())) return 6;
        int result=checkPackets(stream.Get(),packet,format);
        client->Stop();
        CloseHandle(packet);
        return result;
    }
    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!selected(window,pid) || GetFileType(out)!=FILE_TYPE_PIPE || FAILED(client->Start())) return 6;
    std::vector<BYTE> silence;
    bool running = true;
    while (running && selected(window,pid)) {
        DWORD waited = WaitForSingleObject(packet,100);
        if (waited == WAIT_TIMEOUT) continue;
        if (waited != WAIT_OBJECT_0) break;
        for (;;) {
            UINT32 frames = 0;
            if (FAILED(stream->GetNextPacketSize(&frames))) { running=false; break; }
            if (!frames) break;
            BYTE* data = nullptr;
            DWORD status=0;
            if (FAILED(stream->GetBuffer(&data,&frames,&status,nullptr,nullptr))) { running=false; break; }
            DWORD size = frames*2, written = 0;
            if (status & AUDCLNT_BUFFERFLAGS_SILENT) {
                silence.assign(size,0);
                data=silence.data();
            }
            running = data && selected(window,pid) && WriteFile(out,data,size,&written,nullptr) && written==size;
            if (FAILED(stream->ReleaseBuffer(frames))) running=false;
            if (!running) break;
        }
    }
    client->Stop();
    CloseHandle(packet);
    return 0;
}

int wmain(int argc, wchar_t** argv) {
    bool selfTest = argc==2 && !wcscmp(argv[1],L"--self-test");
    if (!selfTest && argc!=3) return 2;
    DWORD pid = selfTest ? GetCurrentProcessId() : wcstoul(argv[1],nullptr,10);
    HWND window = selfTest ? nullptr : reinterpret_cast<HWND>(_wcstoui64(argv[2],nullptr,10));
    HANDLE process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,pid);
    if (!process || (!selfTest && (!selected(window,pid) || !allowed(process)))) return 2;
    if (FAILED(CoInitializeEx(nullptr,COINIT_MULTITHREADED))) return 3;
    int result=run(window,pid,selfTest);
    CoUninitialize();
    CloseHandle(process);
    return result;
}
