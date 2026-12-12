import { useEffect, useRef, useState } from "react";
import { Check, Loader2, Play, Square } from "lucide-react";
import { toast } from "sonner";
import { cn } from "../../components/ui/utils";
import { FALLBACK_VOICES, fetchVoiceOptions, fetchVoicePreview, type VoiceOption } from "./voiceSupport";

interface VoicePickerProps {
  value: string;
  onChange: (voiceId: string) => void;
  /** What the sample says: the saved or typed greeting. */
  sampleText: string;
  disabled?: boolean;
}

const DEFAULT_SAMPLE = "Hi, thanks for calling. How can I help you today?";

/**
 * Voice cards with a play button each. The sample comes from the backend, which speaks it
 * through the same engine real calls use, so the user hears what callers will hear.
 * Samples are kept per voice and text for the life of the page.
 */
export function VoicePicker({ value, onChange, sampleText, disabled = false }: VoicePickerProps) {
  const [voices, setVoices] = useState<VoiceOption[]>(FALLBACK_VOICES);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const urlsRef = useRef<Map<string, string>>(new Map());
  const requestRef = useRef(0);

  useEffect(() => {
    let alive = true;
    fetchVoiceOptions()
      .then((list) => {
        if (alive && list.length) setVoices(list);
      })
      .catch(() => {
        // keep the built-in list
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const urls = urlsRef.current;
    return () => {
      audioRef.current?.pause();
      urls.forEach((url) => URL.revokeObjectURL(url));
      urls.clear();
    };
  }, []);

  const stop = () => {
    requestRef.current += 1;
    audioRef.current?.pause();
    audioRef.current = null;
    setPlayingId(null);
    setLoadingId(null);
  };

  const play = async (voice: VoiceOption) => {
    if (playingId === voice.id || loadingId === voice.id) {
      stop();
      return;
    }
    stop();
    const request = requestRef.current;
    const text = sampleText.trim() || DEFAULT_SAMPLE;
    const key = `${voice.id}\n${text}`;
    let url = urlsRef.current.get(key);
    if (!url) {
      setLoadingId(voice.id);
      try {
        const blob = await fetchVoicePreview(voice.id, text);
        url = URL.createObjectURL(blob);
        urlsRef.current.set(key, url);
      } catch (err) {
        if (request === requestRef.current) {
          setLoadingId(null);
          toast.error(err instanceof Error ? err.message : "Could not play this voice");
        }
        return;
      }
      if (request !== requestRef.current) return; // another voice was picked meanwhile
      setLoadingId(null);
    }
    const audio = new Audio(url);
    audioRef.current = audio;
    audio.onended = () => {
      if (audioRef.current === audio) setPlayingId(null);
    };
    setPlayingId(voice.id);
    audio.play().catch(() => {
      if (audioRef.current === audio) setPlayingId(null);
      toast.error("Your browser blocked audio playback");
    });
  };

  return (
    <div className="space-y-2">
      <div role="radiogroup" aria-label="Voice" className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {voices.map((voice) => {
          const selected = voice.id === value;
          const busy = loadingId === voice.id;
          const playing = playingId === voice.id;
          return (
            <div
              key={voice.id}
              className={cn(
                "flex items-center gap-3 rounded-[10px] border px-3 py-2 transition-colors",
                selected ? "border-primary bg-primary/5 ring-1 ring-primary/30" : "border-border bg-background hover:bg-muted/50",
              )}
            >
              <button
                type="button"
                onClick={() => play(voice)}
                aria-label={playing || busy ? `Stop ${voice.label}` : `Play ${voice.label}`}
                className={cn(
                  "flex h-8 w-8 shrink-0 items-center justify-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  playing ? "border-primary bg-primary text-primary-foreground" : "border-border bg-muted/60 text-foreground hover:bg-muted",
                )}
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : playing ? (
                  <Square className="h-3.5 w-3.5 fill-current" />
                ) : (
                  <Play className="h-4 w-4 translate-x-[1px] fill-current" />
                )}
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={selected}
                disabled={disabled}
                onClick={() => onChange(voice.id)}
                className="flex min-w-0 flex-1 items-center justify-between gap-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-md disabled:cursor-not-allowed disabled:opacity-60"
              >
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-foreground">
                    {voice.label}
                    <span className="ml-1.5 text-xs font-normal text-muted-foreground capitalize">· {voice.gender}</span>
                  </span>
                  <span className="block truncate text-xs text-muted-foreground">{voice.description}</span>
                </span>
                {selected && <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />}
              </button>
            </div>
          );
        })}
      </div>
      <p className="text-xs text-muted-foreground">
        Press play to hear your greeting in that voice. The first play of each voice takes a few seconds.
      </p>
    </div>
  );
}
