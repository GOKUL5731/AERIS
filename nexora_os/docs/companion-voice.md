# Aeris voice and camera

On Windows, open the separate 3D companion from the Aeris tray menu. While the character is visible on an unlocked desktop it takes over background listening. Say “Mira, open Calculator and add five plus ten.” After a reply, follow up within 30 seconds or say the name again. The microphone button and “stop listening” pause background listening across both windows. Click the microphone again to resume.

The camera button remembers the local choice on this Windows account. Cam means tracking is enabled. Face indicates recent face detection. Tracking supplies gaze and hand signals. Identity matching requires separate session enrollment. Minimize the character to stop its camera and return listening to the dashboard. Windows lock pauses both. Close the character to leave the dashboard in control.

## Recognition

While Aeris is speaking in hands-free conversation, say “Kai, pause” or “Mira, konjam wait” to hold the remaining speech in memory for up to 90 seconds. Say “Aeris, continue”, “Mira, continue pannunga” or “மீரா தொடரவும்” to resume. Within the first 30 seconds you can omit the name. The dashboard also offers **Resume speech**. Stopping speech, ending Talk, clearing the conversation or muting replies discards the held position. Only one explicit pause is kept.

For a quick question during speech, say “G, what is a profile?” directly. Aeris answers and resumes the earlier audio automatically. The recognizer requires a pause transcribed as punctuation after a single G or the greeting “Hey G” for these questions and routine commands. Use Mira or Kai if recognition drops the punctuation.

Run the project Python interpreter with scripts/setup-whisper-base.py to install the pinned multilingual Base model. It verifies all four local files. Keep Whisper Small installed for standard speech and uncertain controls. Test with scripts/check_hf_voice.py --gpu --auto or scripts/check_interrupt_audio.py. Both synthesize samples without opening the microphone. Timing excludes human speaking time.

The short control check uses a vocabulary hint for playback words. Only addressed playback controls can finish on the first pass. Other requests go to the full recognizer. Under memory pressure the CPU path keeps a warm Small model instead of loading Base over it. Run `scripts/check_interrupt_ui.py` with the built frontend for Edge playback offsets, interruption handling and cancellation using scripted transcripts and silent audio.

## Mobile audio recovery

With automatic speech enabled, the companion checks the phone's audio output before requesting speech, after decoding a sentence and while playing it. For temporary interruptions it retries the same audio context. If playback still needs a gesture after 1.5 seconds, tap **Resume audio** to continue. The player waits up to 20 seconds before leaving the reply available through **Listen**. Cancelling or leaving the page ends the pending recovery.

Run `scripts/check_mobile_voice.py --output` to test suspended output, manual resume and cancellation in a phone-sized Edge window. Use `--recovery` to check interruption handling after transcription, speech and server failures. With no flags the script checks the longer paired conversation flow. The scripts use simulated input and service responses. Physical iPhone route changes still need device testing.

## Optional Higgsfield images

Set HF_API_KEY_ID and HF_API_KEY_SECRET privately in the Windows environment inherited by Aeris, then restart. These are Higgsfield credentials. Never include them in prompts. Check “Higgsfield status” locally. “Generate an image of a lake using Higgsfield” sends the image prompt to Higgsfield for an estimate, then asks for Windows approval before generation. Stopping locally does not guarantee cancellation or a refund. Check the provider history before retrying. Without the provider name the existing image service remains the default.

Model and service references

- [Whisper Base](https://huggingface.co/Systran/faster-whisper-base)
- [SOUL V2](https://docs.higgsfield.ai/docs/quickstart)
- [Billing](https://docs.higgsfield.ai/docs/concepts/billing-and-retention)
