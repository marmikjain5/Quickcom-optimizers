import { useEffect, useState } from 'react';
import { Camera, LayoutDashboard, Moon, Sun } from 'lucide-react';
import AppNew from './AppNew';
import PhotoWorkflow from './PhotoWorkflow';

export default function RootApp() {
  const [photoTab, setPhotoTab] = useState(false);
  const [light, setLight] = useState(false);
  useEffect(() => { document.body.classList.toggle('theme-light', light); return () => document.body.classList.remove('theme-light'); }, [light]);
  useEffect(() => { const openPhoto = () => setPhotoTab(true); window.addEventListener('quickcom:open-photo', openPhoto); return () => window.removeEventListener('quickcom:open-photo', openPhoto); }, []);
  const themeButton = <button onClick={() => setLight(!light)} aria-label="Toggle light and dark mode" className="fixed right-5 top-5 z-[600] flex items-center gap-2 rounded-full border border-[#3b4350] bg-[#151922] px-3 py-2 text-[10px] font-bold text-[#d8d9de] shadow-lg">{light ? <Moon size={14}/> : <Sun size={14} className="text-[#f7d800]"/>}{light ? 'Dark mode' : 'Light mode'}</button>;
  return photoTab ? <div className="flex min-h-screen bg-[#0d1015]">{themeButton}<aside className="flex w-[226px] shrink-0 flex-col border-r border-[#20252e] bg-[#101319] p-[28px_18px_22px]"><div className="mb-12 flex items-center gap-2 text-lg font-extrabold"><span className="grid h-7 w-7 place-items-center rounded-lg bg-[#f7d800] text-[#141414]">Q</span>quickcom<span className="text-[#6f7580]">.ops</span></div><div className="px-3 pb-3 text-[10px] tracking-[1.5px] text-[#747b88] mono">OPERATIONS CONTROL</div><button onClick={() => setPhotoTab(false)} className="mb-1 flex w-full items-center gap-3 rounded-lg p-3 text-left text-sm font-semibold text-[#8b919c]"><LayoutDashboard size={16}/>Overview</button><button className="mb-1 flex w-full items-center gap-3 rounded-lg bg-[#242a34] p-3 text-left text-sm font-semibold text-white"><Camera size={16} className="text-[#f7d800]"/>Photo verification</button><div className="mt-auto rounded border border-[#303641] p-2.5 text-[9px] text-[#a5aab3] mono">● SYNTHETIC / REPRODUCIBLE</div></aside><main className="mx-auto w-full max-w-[1600px] p-5 md:p-[26px_34px_22px]"><div className="mb-5"><div className="text-[10px] tracking-[1.5px] text-[#747b88] mono">QUICKCOM OPS / PROPOSAL 03</div><h1 className="mt-1 text-[26px] font-bold">Photo verification</h1></div><PhotoWorkflow/></main></div> : <div className="relative">{themeButton}<AppNew/></div>;
}
