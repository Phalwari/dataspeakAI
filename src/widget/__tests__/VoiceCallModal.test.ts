import { describe, expect, it } from 'vitest';
import {
  computeFloatRms,
  downsamplePcm,
  downsampleTo16kPcm,
  getVoiceActivityLabel,
} from '../ui/VoiceCallModal';

describe('VoiceCallModal helpers & state machine', () => {
  it('downsamples PCM16 accurately to 24 kHz and 16 kHz', () => {
    const input = new Float32Array(480);
    for (let i = 0; i < input.length; i++) {
      input[i] = 0.5;
    }
    const buf24 = downsamplePcm(input, 48000, 24000);
    expect(buf24.byteLength).toBe(240 * 2);

    const buf16 = downsampleTo16kPcm(input, 48000);
    expect(buf16.byteLength).toBe(160 * 2);
  });

  it('computes RMS energy safely for empty and non-empty buffers', () => {
    expect(computeFloatRms(new Float32Array(0))).toBe(0);
    expect(computeFloatRms(new Float32Array([0.5, -0.5]))).toBeCloseTo(0.5, 4);
  });

  it('never reports Listening when microphone is blocked or call is connecting/ended', () => {
    expect(
      getVoiceActivityLabel({
        status: 'mic_error',
        isMuted: false,
        isAgentSpeaking: false,
        agentState: 'idle',
      })
    ).toBe('Microphone blocked');

    expect(
      getVoiceActivityLabel({
        status: 'connecting',
        isMuted: false,
        isAgentSpeaking: false,
        agentState: 'idle',
      })
    ).toBe('Connecting...');

    expect(
      getVoiceActivityLabel({
        status: 'ended',
        isMuted: false,
        isAgentSpeaking: false,
        agentState: 'idle',
      })
    ).toBe('Call ended');
  });

  it('shows Searching..., Thinking..., Speaking, Muted, and Listening in priority order', () => {
    expect(
      getVoiceActivityLabel({
        status: 'connected',
        isMuted: false,
        isAgentSpeaking: true,
        agentState: 'searching',
      })
    ).toBe('Speaking');

    expect(
      getVoiceActivityLabel({
        status: 'connected',
        isMuted: false,
        isAgentSpeaking: false,
        agentState: 'searching',
      })
    ).toBe('Searching...');

    expect(
      getVoiceActivityLabel({
        status: 'connected',
        isMuted: false,
        isAgentSpeaking: false,
        agentState: 'thinking',
      })
    ).toBe('Thinking...');

    expect(
      getVoiceActivityLabel({
        status: 'connected',
        isMuted: true,
        isAgentSpeaking: false,
        agentState: 'idle',
      })
    ).toBe('Muted');

    expect(
      getVoiceActivityLabel({
        status: 'connected',
        isMuted: false,
        isAgentSpeaking: false,
        agentState: 'idle',
      })
    ).toBe('Listening');
  });
});
