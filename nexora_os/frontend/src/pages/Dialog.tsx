import React, { useState, useEffect, useRef, useCallback } from 'react';
import AerisOrb from '../components/AerisOrb';
import { useChat } from '../hooks/useChat';
import { useWebSocket } from '../hooks/useWebSocket';
import { useQuery } from '@tanstack/react-query';
import { RotateCw, Pause, Play, Square, Plus, Check, Wand2, MessageCircle, Monitor, Send, Mic, MicOff, Volume2, VolumeX, ImageUp, X } from 'lucide-react';
import { api } from '../lib/api';
import {useLocation, useNavigate} from 'react-router-dom';
import {localTime} from '../lib/time';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

function MarkdownReply({ text }: { text: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        h1: ({children}) => <h1 className="text-xl font-semibold text-on-surface">{children}</h1>,
        h2: ({children}) => <h2 className="text-lg font-semibold text-on-surface">{children}</h2>,
        h3: ({children}) => <h3 className="text-base font-semibold text-on-surface">{children}</h3>,
        p: ({children}) => <p className="text-[14px] text-on-surface leading-relaxed">{children}</p>,
        ul: ({children}) => <ul className="list-disc pl-5 space-y-1 text-[14px] text-on-surface">{children}</ul>,
        ol: ({children}) => <ol className="list-decimal pl-5 space-y-1 text-[14px] text-on-surface">{children}</ol>,
        li: ({children}) => <li>{children}</li>,
        code: ({children}) => <code className="rounded bg-surface-container-high px-1 py-0.5 font-mono text-[12px] text-primary">{children}</code>,
        pre: ({children}) => <pre className="overflow-x-auto rounded bg-surface-container-lowest p-3 text-xs">{children}</pre>,
        a: ({href, children}) => <a href={href} target="_blank" rel="noreferrer" className="text-primary underline">{children}</a>,
        table: ({children}) => <div className="overflow-x-auto"><table className="w-full border-collapse text-sm">{children}</table></div>,
        th: ({children}) => <th className="border border-outline-variant/30 px-2 py-1 text-left">{children}</th>,
        td: ({children}) => <td className="border border-outline-variant/30 px-2 py-1 align-top">{children}</td>,
      }}
    >
      {text}
    </ReactMarkdown>
  );
}

function speechText(markdown: string) {
  return markdown.replace(/```[\s\S]*?```/g, ' code block ').replace(/[`*_#>|]/g, '').replace(/\[(.*?)\]\([^)]*\)/g, '$1');
}

// Speech Recognition hook using Web Speech API
function useSpeechRecognition() {
  const [isListening, setIsListening] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [interimTranscript, setInterimTranscript] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSupported, setIsSupported] = useState(false);
  const recognitionRef = useRef<any>(null);
  const finalTranscriptRef = useRef('');

  useEffect(() => {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRecognition) {
      setIsSupported(true);
      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = 'en-US';
      recognition.maxAlternatives = 1;

      recognition.onresult = (event: any) => {
        let finalChunk = '';
        let interimChunk = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const t = event.results[i][0].transcript;
          if (event.results[i].isFinal) {
            finalChunk += t;
          } else {
            interimChunk += t;
          }
        }
        if (finalChunk) {
          finalTranscriptRef.current = `${finalTranscriptRef.current} ${finalChunk}`.replace(/\s+/g, ' ').trim();
          setTranscript(finalTranscriptRef.current);
        }
        setInterimTranscript(interimChunk.trim());
      };

      recognition.onerror = (event: any) => {
        console.error('Speech recognition error:', event.error);
        setError(event.error || 'speech-recognition-error');
        if (event.error !== 'no-speech') {
          setIsListening(false);
        }
      };

      recognition.onend = () => {
        // Auto-restart if still supposed to be listening
        if (recognitionRef.current?._shouldListen) {
          try { recognition.start(); } catch {}
        } else {
          setIsListening(false);
        }
      };

      recognitionRef.current = recognition;
    }

    return () => {
      if (recognitionRef.current) {
        recognitionRef.current._shouldListen = false;
        try { recognitionRef.current.stop(); } catch {}
      }
    };
  }, []);

  const startListening = useCallback(() => {
    if (recognitionRef.current && !isListening) {
      setError(null);
      setTranscript('');
      setInterimTranscript('');
      finalTranscriptRef.current = '';
      recognitionRef.current._shouldListen = true;
      try {
        recognitionRef.current.start();
        setIsListening(true);
      } catch {}
    }
  }, [isListening]);

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      recognitionRef.current._shouldListen = false;
      try { recognitionRef.current.stop(); } catch {}
      setIsListening(false);
      setInterimTranscript('');
    }
  }, []);

  const resetTranscript = useCallback(() => {
    setTranscript('');
    setInterimTranscript('');
    finalTranscriptRef.current = '';
  }, []);

  return { isListening, transcript, interimTranscript, error, isSupported, startListening, stopListening, resetTranscript };
}

function useSpeechSynthesis() {
  const [isSupported, setIsSupported] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [isSpeaking, setIsSpeaking] = useState(false);

  useEffect(() => {
    setIsSupported(typeof window !== 'undefined' && 'speechSynthesis' in window);
    return () => {
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const speak = useCallback((text: string) => {
    if (!enabled || !isSupported || !text.trim()) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text.replace(/\s+/g, ' ').slice(0, 900));
    utterance.lang = 'en-US';
    utterance.rate = 1.02;
    utterance.pitch = 1;
    utterance.volume = 1;
    const voices = window.speechSynthesis.getVoices();
    const preferred = voices.find(v => /natural|online|zira|aria|guy|english/i.test(v.name)) || voices.find(v => v.lang?.startsWith('en'));
    if (preferred) utterance.voice = preferred;
    utterance.onstart = () => setIsSpeaking(true);
    utterance.onend = () => setIsSpeaking(false);
    utterance.onerror = () => setIsSpeaking(false);
    window.speechSynthesis.speak(utterance);
  }, [enabled, isSupported]);

  const stop = useCallback(() => {
    if (isSupported) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
    }
  }, [isSupported]);

  return { isSupported, enabled, setEnabled, isSpeaking, speak, stop };
}

export default function Dialog() {
  const location = useLocation();
  const navigate = useNavigate();
  const handledCommand = useRef<string | null>(null);
  const { sendMessage, isLoading, cancelPending } = useChat();
  const { modules } = useWebSocket();
  const edgeOnline = modules.some((module: any) => module.name === 'Windows Edge' && module.status === 'online');
  const [input, setInput] = useState('');
  const [executionMode, setExecutionMode] = useState<'auto' | 'answer' | 'desktop'>('auto');
  const [referenceImagePath, setReferenceImagePath] = useState<string | undefined>();
  const [referenceImageName, setReferenceImageName] = useState('');
  const [referenceError, setReferenceError] = useState('');
  const imageInputRef = useRef<HTMLInputElement>(null);
  const localRuntime = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname);
  const chatCapabilities = useQuery({queryKey: ['chat-capabilities'], queryFn: api.chatCapabilities, enabled: localRuntime, retry: false});
  const modesAvailable = localRuntime && ['auto', 'answer', 'desktop'].every(mode => chatCapabilities.data?.execution_modes?.includes(mode));
  const [messages, setMessages] = useState<any[]>([
    {
      id: 'welcome',
      sender: 'aeris',
      text: edgeOnline
        ? 'Your Windows connector is online. What would you like to work on?'
        : 'What would you like to work on?',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    }
  ]);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const sessionId = 'aeris-main';
  const history = useQuery({queryKey: ['conversations', sessionId], queryFn: () => api.getConversations(sessionId, 80), retry: false});
  const historyHydrated = useRef(false);
  useEffect(() => {
    if (history.isPending || historyHydrated.current) return;
    historyHydrated.current = true;
    const turns = history.data?.turns;
    if (turns?.length) setMessages(turns.filter((row: any) => ['user', 'assistant'].includes(row.role)).map((row: any) => ({
      id: `history_${row.id}`, sender: row.role === 'user' ? 'user' : 'aeris', text: row.content,
      timestamp: localTime(row.timestamp ?? row.created_at, {hour: '2-digit', minute: '2-digit'}),
    })));
  }, [history.isPending, history.data]);
  const [goalId, setGoalId] = useState<string | undefined>(() => {
    try { return localStorage.getItem('aeris-active-goal') || undefined; } catch { return undefined; }
  });
  const [newGoal, setNewGoal] = useState(false);
  const [goalBusy, setGoalBusy] = useState(false);
  const [goalError, setGoalError] = useState('');
  const goal = useQuery({ queryKey: ['goal', goalId], queryFn: () => api.getGoal(goalId!), enabled: !!goalId, refetchInterval: 3000, retry: false });
  const updateGoal = async (operation: 'pause' | 'resume' | 'cancel' | 'complete') => {
    if (!goalId || goalBusy) return;
    setGoalBusy(true);
    setGoalError('');
    try {
      await api.updateGoal(goalId, operation);
      if (operation === 'cancel') cancelPending();
      await goal.refetch();
    }
    catch (error) { setGoalError(error instanceof Error ? error.message : String(error)); }
    finally { setGoalBusy(false); }
  };
  const resumeRun = async (runId: string) => {
    if (!goalId || goalBusy) return;
    setGoalBusy(true);
    setGoalError('');
    try {
      const response = await api.resumeRun(goalId, runId);
      if (response.status !== 'ok') setGoalError(response.result.message || 'Execution did not verify');
      await goal.refetch();
    } catch (error) { setGoalError(error instanceof Error ? error.message : String(error)); }
    finally { setGoalBusy(false); }
  };
  const retryGoal = async () => {
    if (!goalId || goalBusy || isLoading) return;
    setGoalBusy(true);
    setGoalError('');
    try {
      const response = await api.retryGoal(goalId);
      if (response.status !== 'ok') setGoalError(response.result.waiting_for
        ? `Waiting: ${response.result.waiting_for.reason}`
        : response.result.message || response.result.status || 'Retry did not verify');
      await goal.refetch();
    } catch (error) { setGoalError(error instanceof Error ? error.message : String(error)); }
    finally { setGoalBusy(false); }
  };
  const { isListening, transcript, interimTranscript, error: speechError, isSupported, startListening, stopListening, resetTranscript } = useSpeechRecognition();
  const tts = useSpeechSynthesis();

  useEffect(() => {
    setMessages(prev => prev.map(message => (
      message.id === 'welcome'
        ? {
            ...message,
            text: edgeOnline
              ? 'Your Windows connector is online. What would you like to work on?'
              : 'What would you like to work on?',
          }
        : message
    )));
  }, [edgeOnline]);

  // Sync speech transcript into input field in real-time
  useEffect(() => {
    if (isListening) {
      const liveText = `${transcript} ${interimTranscript}`.replace(/\s+/g, ' ').trim();
      setInput(liveText);
    }
  }, [transcript, interimTranscript, isListening]);

  useEffect(() => {
    const pane=bottomRef.current?.parentElement
    if(!pane)return
    const frame=requestAnimationFrame(()=>{
      const last=pane.querySelectorAll<HTMLElement>('.chat-entry').item(messages.length-1)
      if(last&&last.offsetHeight>pane.clientHeight){
        pane.scrollTop+=last.getBoundingClientRect().top-pane.getBoundingClientRect().top-8
      }else pane.scrollTop=pane.scrollHeight
    })
    return ()=>cancelAnimationFrame(frame)
  }, [messages]);

  const sendText = async (textToSend: string) => {
    if (!textToSend || isLoading || goalBusy || history.isPending) return;
    
    // Stop listening if active
    if (isListening) {
      stopListening();
      resetTranscript();
    }
    
    const userMsg = {
      id: Date.now().toString(),
      sender: 'user',
      text: textToSend,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };
    
    setMessages(prev => [...prev, userMsg]);
    setInput('');
    
    try {
      const response = await sendMessage.mutateAsync({ text: userMsg.text, sessionId, goalId: newGoal ? undefined : goalId, newGoal, executionMode: modesAvailable ? executionMode : 'auto', referenceImagePath });
      setReferenceImagePath(undefined);
      setReferenceImageName('');
      if (response.goal_id) {
        setGoalId(response.goal_id);
        setNewGoal(false);
        try { localStorage.setItem('aeris-active-goal', response.goal_id); } catch {}
      }
      const aerisText = response.text || response.response || 'The server returned no reply. Check the task details before retrying.';
      
      // Keep execution metadata in memory for diagnostics, but do not render it
      // in the normal chat card. The assistant reply should feel conversational.
      const execResult = response.execution_result || response.result;
      
      setMessages(prev => [...prev, {
        id: response.id || Date.now().toString(),
        sender: 'aeris',
        text: aerisText,
        execution_result: execResult,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      }]);
      tts.speak(speechText(aerisText));
    } catch (e: any) {
      if (e?.name === 'AbortError') return;
      setMessages(prev => [...prev, {
        id: Date.now().toString(),
        sender: 'aeris',
        text: `Error: ${e?.message || 'Failed to process request.'}`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      }]);
    }
  };

  const handleSend = () => sendText(input.trim());
  const selectReferenceImage = async (file?: File) => {
    if (!file) return;
    setReferenceError('');
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error('Reference image could not be read.'));
        reader.onload = () => resolve(String(reader.result || ''));
        reader.readAsDataURL(file);
      });
      const uploaded = await api.uploadReferenceImage(file.name, dataUrl);
      setReferenceImagePath(uploaded.reference_image_path);
      setReferenceImageName(uploaded.name);
    } catch (error: any) {
      setReferenceError(error?.message || 'Reference image could not be uploaded.');
    }
  };
  useEffect(() => {
    const command = location.state?.aerisCommand;
    if (history.isPending || !command || typeof command.id !== 'string' || typeof command.text !== 'string' || handledCommand.current === command.id) return;
    handledCommand.current = command.id;
    // Clear the navigation payload before dispatch so refresh/back cannot repeat an action.
    navigate(location.pathname, {replace: true, state: null});
    void sendText(command.text.trim());
  }, [location.state, history.isPending]);

  const toggleVoice = () => {
    if (isListening) {
      stopListening();
    } else {
      resetTranscript();
      startListening();
      textareaRef.current?.focus();
    }
  };

  return (
    <section aria-label="Chat" className="workspace-chat">
      <div className="chat-title">
        <h1>Chat</h1>
        <AerisOrb phase={tts.isSpeaking ? 'Speaking' : isListening ? 'Listening' : isLoading ? 'Thinking' : 'Ready'} />
        <button type="button" onClick={()=>bottomRef.current?.parentElement?.scrollTo({top:bottomRef.current.parentElement.scrollHeight})}>Latest ↓</button>
      </div>
      <div className="chat-history">
        {messages.map(msg => (
          msg.sender === 'user' ? (
            <div key={msg.id} className="chat-entry flex flex-col items-end gap-1.5">
              <div className="max-w-[90%] bg-surface-container-high/80 rounded-2xl rounded-tr-sm px-4 sm:px-5 py-3 sm:py-3.5 shadow-sm border border-outline-variant/20">
                <p className="text-on-surface text-[14px] leading-relaxed whitespace-pre-wrap">{msg.text}</p>
              </div>
              <span className="font-label-xs text-xs text-outline pr-1">{msg.timestamp}</span>
            </div>
          ) : (
            <div key={msg.id} className="chat-entry flex flex-col items-start gap-3">
              <div className="flex items-center gap-2">
                <div className="w-5 h-5 rounded-full bg-primary/20 flex items-center justify-center">
                  <span className="w-2 h-2 rounded-full bg-primary"></span>
                </div>
                <span className="font-headline-sm text-xs font-semibold text-primary uppercase tracking-wider">AERIS</span>
                <span className="font-label-xs text-xs text-outline">• {msg.timestamp}</span>
              </div>
              <div className="chat-answer">
                <MarkdownReply text={msg.text} />
                
                <button
                  onClick={() => tts.speak(speechText(msg.text))}
                  disabled={!tts.isSupported}
                  className="self-start text-xs text-outline hover:text-primary disabled:opacity-40 transition-colors px-2 py-2 min-h-9"
                >
                  Speak this reply
                </button>
              </div>
            </div>
          )
        ))}
        {isLoading && (
          <div className="flex items-center gap-3 text-outline">
            <span className="material-symbols-outlined animate-spin text-primary">progress_activity</span>
            <span className="text-sm">Working on it...</span>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input Area */}
      <div className="chat-controls">
        <div className="w-full max-w-5xl bg-surface-container-lowest border border-outline-variant/30 rounded-2xl p-2 shadow-lg flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 pt-1">
            <span className="text-[11px] font-mono text-primary truncate">
              {newGoal ? 'New goal' : goal.data ? `${goal.data.goal.status} · ${goal.data.goal.task_count} tasks` : goalId ? 'Goal status unavailable' : 'No active goal'}
            </span>
            <div className="flex items-center gap-1">
              <button type="button" title="Start a new goal" aria-label="Start a new goal" onClick={() => { setNewGoal(true); setGoalError(''); }} className="p-2 text-outline hover:text-primary"><Plus size={16} /></button>
              {isLoading && <button type="button" title="Stop waiting for this request" aria-label="Stop waiting for this request" onClick={cancelPending} className="p-2 text-error hover:text-error/80"><Square size={16} /></button>}
              {goal.data && !['CANCELLED', 'COMPLETED'].includes(goal.data.goal.status) && <>
                <button type="button" title={goal.data.goal.status === 'PAUSED' ? 'Resume goal' : 'Pause goal'} aria-label={goal.data.goal.status === 'PAUSED' ? 'Resume goal' : 'Pause goal'} disabled={goalBusy} onClick={() => updateGoal(goal.data.goal.status === 'PAUSED' ? 'resume' : 'pause')} className="p-2 text-outline hover:text-primary disabled:opacity-40">{goal.data.goal.status === 'PAUSED' ? <Play size={16} /> : <Pause size={16} />}</button>
                <button type="button" title="Cancel goal" aria-label="Cancel goal" disabled={goalBusy} onClick={() => updateGoal('cancel')} className="p-2 text-outline hover:text-error disabled:opacity-40"><Square size={16} /></button>
                <button type="button" title="Complete verified goal" aria-label="Complete verified goal" disabled={goalBusy || !(goal.data.goal.can_complete ?? (goal.data.tasks.length > 0 && goal.data.tasks.every(task => task.status === 'SUCCESS') && !goal.data.execution?.runs.some(run => run.state !== 'COMPLETED')))} onClick={() => updateGoal('complete')} className="p-2 text-outline hover:text-primary disabled:opacity-40"><Check size={16} /></button>
              </>}
            </div>
          </div>
          {goal.data?.goal.waiting_for && <div role="status" className="flex items-center justify-between gap-2 px-3 text-xs text-outline min-w-0">
            <span className="min-w-0 break-words">Waiting: {goal.data.goal.waiting_for.reason}</span>
            {localRuntime && goal.data.goal.status === 'WAITING' && goal.data.goal.waiting_for.safe_to_replan && <button type="button" title="Retry waiting goal" aria-label="Retry waiting goal" disabled={goalBusy || isLoading} onClick={retryGoal} className="p-2 shrink-0 text-primary disabled:opacity-40"><RotateCw size={16} /></button>}
          </div>}
          {goal.data?.execution?.runs.filter(run => !['COMPLETED', 'CANCELLED'].includes(run.state)).slice(-2).map(run => (
            <div key={run.id} className="flex items-center justify-between gap-2 px-3 text-xs min-w-0">
              <span className={run.state === 'UNCERTAIN' ? 'text-error' : 'text-outline'}>
                {run.state === 'UNCERTAIN' ? 'Outcome uncertain' : run.state} · {run.next_step} verified steps
              </span>
              {run.state === 'PAUSED' && <button type="button" title="Continue from checkpoint" aria-label="Continue from checkpoint" disabled={goalBusy || goal.data.goal.status !== 'ACTIVE'} onClick={() => resumeRun(run.id)} className="p-2 shrink-0 text-primary disabled:opacity-40"><Play size={16} /></button>}
            </div>
          ))}
          {goalError && <p role="alert" className="px-3 text-xs text-error">{goalError}</p>}
          {referenceError && <p role="alert" className="px-3 text-xs text-error">{referenceError}</p>}
          {referenceImageName && <div className="flex items-center gap-2 px-3 text-xs text-primary min-w-0"><ImageUp size={14}/><span className="truncate">Reference: {referenceImageName}</span><button type="button" title="Remove reference image" aria-label="Remove reference image" onClick={() => { setReferenceImagePath(undefined); setReferenceImageName(''); }} className="p-1 text-outline hover:text-error"><X size={14}/></button></div>}
          {history.isError && <p role="alert" className="px-3 text-xs text-error">Conversation history unavailable</p>}
          {/* Voice indicator */}
          {isListening && (
            <div className="flex items-center gap-2 px-3 py-1.5 bg-error/10 border border-error/20 rounded-lg mx-1">
              <span className="w-2 h-2 rounded-full bg-error animate-pulse"></span>
              <span className="text-xs text-error font-mono">Listening — speak, then Send...</span>
            </div>
          )}
          {speechError && (
            <div className="flex items-center gap-2 px-3 py-1.5 bg-error/10 border border-error/20 rounded-lg mx-1">
              <span className="material-symbols-outlined text-error text-sm">warning</span>
              <span className="text-xs text-error font-mono">Voice input warning: {speechError}</span>
            </div>
          )}
          <textarea
            ref={textareaRef}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); } }}
            placeholder={isListening ? "Speak now — your words will appear here..." : "Ask anything, or say what to do next..."}
            className="w-full bg-transparent resize-none outline-none text-[16px] sm:text-body-md text-on-surface p-3 max-h-24 sm:max-h-32"
            rows={2}
          />
          <div className="flex justify-between items-center gap-2 px-2 pb-1">
            <div className="flex gap-1 sm:gap-2 min-w-0">
              <input ref={imageInputRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={event => { void selectReferenceImage(event.target.files?.[0]); event.currentTarget.value = ''; }}/>
              <button type="button" title="Choose a drawing reference image" aria-label="Choose a drawing reference image" disabled={isLoading} onClick={() => imageInputRef.current?.click()} className="w-8 h-8 shrink-0 rounded grid place-items-center text-outline hover:text-primary hover:bg-surface-container disabled:opacity-40"><ImageUp size={17}/></button>
              {modesAvailable && <div role="group" aria-label="Request mode" className="flex shrink-0 items-center gap-0.5">
                {([{mode: 'auto', label: 'Auto mode', Icon: Wand2}, {mode: 'answer', label: 'Answer mode', Icon: MessageCircle}, {mode: 'desktop', label: 'Computer mode', Icon: Monitor}] as const).map(({mode, label, Icon}) => (
                  <button key={mode} type="button" title={label} aria-label={label} aria-pressed={executionMode === mode} disabled={isLoading} onClick={() => setExecutionMode(mode)} className={`w-8 h-8 grid place-items-center rounded disabled:opacity-40 ${executionMode === mode ? 'bg-primary/15 text-primary' : 'text-outline hover:bg-surface-container'}`}><Icon size={16}/></button>
                ))}
              </div>}
              {isSupported && (
                <button
                  onClick={toggleVoice}
                  className={`w-8 h-8 shrink-0 rounded transition-all grid place-items-center ${
                    isListening
                      ? 'bg-error/20 text-error border border-error/30 shadow-sm'
                      : 'text-outline hover:text-on-surface hover:bg-surface-container'
                  }`}
                  title={isListening ? 'Stop listening' : 'Start voice input'}
                >
                  {isListening ? <MicOff size={18}/> : <Mic size={18}/>}
                </button>
              )}
              {tts.isSupported && (
                <button
                  onClick={() => {
                    if (tts.isSpeaking) tts.stop();
                    else tts.setEnabled(!tts.enabled);
                  }}
                  className={`w-8 h-8 shrink-0 rounded transition-all grid place-items-center ${
                    tts.enabled
                      ? 'text-primary bg-primary/10 border border-primary/20'
                      : 'text-outline hover:text-on-surface hover:bg-surface-container'
                  }`}
                  title={tts.isSpeaking ? 'Stop speaking' : tts.enabled ? 'Disable spoken replies' : 'Enable spoken replies'}
                >
                  {tts.isSpeaking ? <Square size={18}/> : tts.enabled ? <Volume2 size={18}/> : <VolumeX size={18}/>}
                </button>
              )}
              {!isSupported && (
                <span className="text-[11px] text-outline self-center truncate">STT unsupported</span>
              )}
            </div>
            <button 
              aria-label="Send"
              title="Send"
              onClick={handleSend}
              disabled={!input.trim() || isLoading || goalBusy || history.isPending}
              className="min-w-9 h-9 px-2 sm:px-4 bg-primary text-surface rounded-md font-label-md font-semibold hover:bg-primary-fixed disabled:opacity-50 transition-colors flex items-center justify-center gap-2 shrink-0"
            >
              <span className="hidden sm:inline">Send</span>
              <Send size={18} aria-hidden="true"/>
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
