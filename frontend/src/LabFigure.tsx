import { useId } from 'react';
import type { Variant } from './types';

/** An isolated mark for the workbench, built from the two control layers. */
export function LabMark() {
  return <svg viewBox="0 0 36 36" width="32" height="32" fill="none" aria-hidden="true">
    <path d="M1 22.5 18 13l17 9.5L18 32Z" fill="currentColor"/>
    <path d="M1 13.5 18 4l17 9.5L18 23Z" fill="#ff682e"/>
  </svg>;
}

const pinOffsets = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
function Plate({ y, active, top }: Readonly<{ y: number; active: boolean; top: string }>) {
  const edge = active ? '#ff9468' : '#9da6ac';
  return <g transform={`translate(264 ${y})`} stroke={edge} strokeWidth=".95" strokeLinejoin="round">
    <path d="M-112 0 0 53 112 0v10L0 63-112 10Z" fill={active ? '#c54818' : '#20252b'} />
    <path d="M0 53 112 0v10L0 63Z" fill={active ? '#ee591e' : '#373d43'} />
    <path d="M-112 0 0-53 112 0 0 53Z" fill={active ? '#ff7035' : '#292f35'} />
    <path d="M-95 0 0-45 95 0 0 45Z" fill={top} stroke={active ? '#ffb28a' : '#636e76'} />
    {pinOffsets.map(i => <path key={i} d={`M${8+i*10} ${53-i*4.74}v4`} />)}
    <circle cx="-97" cy="12" r="1.7" fill={edge} stroke="none" />
  </g>;
}

function Leader({ x, y, label, active }: Readonly<{ x: number; y: number; label: string; active: boolean }>) {
  const side = x < 264 ? -1 : 1;
  return <g transform={`translate(${x} ${y})`} fill={active ? '#ff986b' : '#d7dde0'}>
    <path d={`M0 0 l${side*26} -18 h${side*43}`} stroke="currentColor" color={active ? '#ff986b' : '#8b979f'} fill="none" />
    <circle r="3" />
    <text x={side*78} y="-14" fontSize="13" textAnchor={side === 1 ? 'start' : 'end'}>{label}</text>
  </g>;
}

/** Conceptual view only. It never sets an experiment parameter. */
export function LabFigure({ variant = 'FP' }: Readonly<{ variant?: Variant }>) {
  const id = useId();
  const filter = variant.includes('F');
  const policy = variant.includes('P');
  return <svg className="lab-figure" viewBox="0 0 528 308" aria-hidden="true" fill="none">
    <defs>
      <pattern id={id} width="22" height="10.4" patternUnits="userSpaceOnUse">
        <path d="M0 5.2 11 0 22 5.2 11 10.4Z" stroke="#9ba5ab" strokeWidth=".48" />
      </pattern>
    </defs>
    <g strokeWidth="1" stroke="#77848c" opacity=".6">
      <path d="M5 172 114 224 264 153 431 232 527 186M33 62 232 156 5 264M437 20 273 98M338 244 450 297M265 184 40 291" strokeDasharray="3 5"/>
      <path d="m41 197 37-18 25 12 41-20 66 31m101 0 77 36 46-22 33 16 45-22M80 285l41-19 25 12 52-25M393 160l64-30 32 15 38-18" />
      <path d="m264 170 150 71-150 71-150-71z" fill={`url(#${id})`} strokeDasharray="2 3" opacity=".55"/>
    </g>
    <g stroke="none" fill="#ff793f">
      <circle cx="41" cy="197" r="3"/><circle cx="434" cy="216" r="3"/><circle cx="457" cy="130" r="3"/>
      <circle cx="121" cy="266" r="2"/><circle cx="80" cy="285" r="2"/>
    </g>
    <path d="M152 70V230M376 70V230M264 28V281" stroke="#a9b1b8" strokeWidth=".8" strokeDasharray="2 4" />
    <Plate y={220} active={policy} top={policy ? '#fc713a' : '#242b31'} />
    <Plate y={150} active={false} top={`url(#${id})`} />
    <Plate y={80} active={filter} top={filter ? '#ff773f' : '#303940'} />
    <g transform="matrix(1 .47 -1 .47 264 80)" stroke={filter ? '#9d3515' : '#acb5bd'} strokeWidth="1.2">
      <path d="M-32-31H32V31H-32Z M-25-24H25V24H-25Z"/>
      {[-20,-10,0,10,20].map(v=><path key={v} d={`M${v} -38v7M${v} 31v7M-39 ${v}h7M32 ${v}h7`} />)}
      <path d="M-16-9h32M-16 0h32M-16 9H1" strokeWidth="3" />
    </g>
    <Leader x={342} y={66} label="Filter" active={filter} />
    <Leader x={181} y={152} label="Agent" active={false} />
    <Leader x={342} y={211} label="Rechte" active={policy} />
  </svg>;
}
