import { Pause, Play, RotateCcw, SkipBack, SkipForward } from 'lucide-react';
import { fmtMinutes } from '../lib/format';
import { Badge, Button, Select } from './ui';

export function PlaybackBar({
  length,
  index,
  playing,
  speed,
  onToggle,
  onIndex,
  onSpeed,
  onReset,
  caption,
  checkpointStep,
}: {
  length: number;
  index: number;
  playing: boolean;
  speed: number;
  onToggle: () => void;
  onIndex: (value: number) => void;
  onSpeed: (value: number) => void;
  onReset: () => void;
  caption?: string;
  checkpointStep?: number;
}) {
  const last = Math.max(0, length - 1);
  const absoluteStep = (checkpointStep ?? 0) + index;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" size="icon" onClick={onReset} aria-label="Reset playback" title="Reset playback">
          <RotateCcw className="h-4 w-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onIndex(Math.max(0, index - 1))}
          aria-label="Previous step"
          title="Previous step"
        >
          <SkipBack className="h-4 w-4" />
        </Button>
        <Button variant="primary" size="icon" onClick={onToggle} aria-label={playing ? 'Pause playback' : 'Play simulation'} title={playing ? 'Pause' : 'Play'}>
          {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </Button>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onIndex(Math.min(last, index + 1))}
          aria-label="Next step"
          title="Next step"
        >
          <SkipForward className="h-4 w-4" />
        </Button>
        <div className="ml-1 min-w-[130px]">
          <div className="mono text-sm font-semibold text-slate-100">
            Step {index} / {last}
          </div>
          <div className="text-[11px] text-slate-500">
            +{fmtMinutes(index)} · absolute t={absoluteStep} ({fmtMinutes(absoluteStep)})
          </div>
        </div>
        <label className="ml-auto flex items-center gap-2 text-[11px] text-slate-500">
          Speed
          <Select
            value={String(speed)}
            onChange={(event) => onSpeed(Number(event.target.value))}
            className="h-8 w-[86px] text-xs"
            aria-label="Playback speed"
          >
            <option value="0.25">0.25×</option>
            <option value="0.5">0.5×</option>
            <option value="1">1×</option>
            <option value="2">2×</option>
            <option value="4">4×</option>
          </Select>
        </label>
      </div>
      <div className="flex items-center gap-3">
        <input
          type="range"
          min={0}
          max={last}
          step={1}
          value={index}
          onChange={(event) => onIndex(Number(event.target.value))}
          aria-label="Timeline scrubber"
          className="h-1.5 flex-1 cursor-pointer appearance-none rounded-full bg-ink-700 accent-[#ff6b2c]"
        />
        {caption && <Badge tone="neutral">{caption}</Badge>}
      </div>
    </div>
  );
}
