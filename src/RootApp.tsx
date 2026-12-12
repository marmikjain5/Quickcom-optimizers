import { useEffect, useState } from 'react';
import { Camera, LayoutDashboard, Moon, Sun } from 'lucide-react';
import AppNew from './AppNew';
import PhotoWorkflow from './PhotoWorkflow';

export default function RootApp() {
  const [photoTab, setPhotoTab] = useState(false);
  const [light, setLight] = useState(false);
  useEffect(() => { document.body.classList.toggle('theme-light', light); return () => document.body.classList.remove('theme-light'); }, [light]);
  const themeButton = <button onClick={() => setLight(!light)} aria-label="Toggle light and dark mode" className="fixed right-5 top-5 z-[600] flex items-center gap-2 rounded-full border border-[#3b4350] bg-[#151922] px-3 py-2 text-[10px] font-bold text-[#d8d9de] shadow-lg">{light ? <Moon size={14}/> : <Sun size={14} className="text-[#f7d800]"/>}{light ? 'Dark mode' : 'Light mode'}</button>;
  return photoTab ? <div className="min-h-screen bg-[#0d1015] p-5 md:p-[26px_34px_22px]">{themeButton}<div className="mx-auto max-w-[1600px]"><div className="mb-5 flex items-center justify-between pr-32"><div><div className="text-[10px] tracking-[1.5px] text-[#747b88] mono">QUICKCOM OPS / PROPOSAL 03</div><h1 className="mt-1 text-[26px] font-bold">Photo verification</h1></div><button onClick={() => setPhotoTab(false)} className="flex items-center gap-2 rounded border border-[#303743] bg-[#151922] px-3 py-2 text-[11px] font-bold text-[#c5cad1]"><LayoutDashboard size={14}/> Back to dashboard</button></div><PhotoWorkflow/></div></div> : <div className="relative">{themeButton}<AppNew/><button onClick={() => setPhotoTab(true)} className="fixed bottom-5 left-4 z-[500] flex w-[194px] items-center gap-3 rounded-lg border border-[#343b48] bg-[#151922] px-3 py-3 text-left text-[11px] font-bold text-[#d8d9de] shadow-lg md:left-[18px]"><Camera size={15} className="text-[#f7d800]"/>Photo verification</button></div>;
}
