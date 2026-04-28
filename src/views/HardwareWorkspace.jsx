import React, { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import { 
  Box, 
  Binary, 
  Settings2, 
  Zap, 
  ShieldCheck,
  Maximize2,
  Grid,
  Loader2,
  CheckCircle2,
  Activity
} from 'lucide-react';

export default function HardwareWorkspace({ project: activeProject }) {
  const [projectData, setProjectData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatedDoc, setGeneratedDoc] = useState(null);

  const fetchProject = async () => {
    if (!activeProject?.id) return;
    try {
      console.log(`[FRONTEND] Sending GET request to /api/projects/${activeProject.id}`);
      const res = await fetch(`/api/projects/${activeProject.id}`);
      console.log(`[FRONTEND] Received response: ${res.status}`);
      const data = await res.json();
      setProjectData(data);
      const hrs = data.documents?.find(d => d.doc_type === 'HRS');
      if (hrs) setGeneratedDoc(hrs);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProject();
  }, [activeProject]);

  const handleGenerate = async () => {
    setIsGenerating(true);
    try {
      console.log(`[FRONTEND] Sending POST request to /api/projects/${activeProject.id}/generate`);
      const res = await fetch(`/api/projects/${activeProject.id}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ doc_types: ['HRS'] })
      });
      console.log(`[FRONTEND] Received response: ${res.status}`);
      if (!res.ok) throw new Error('Generation failed');
      await fetchProject();
      alert("HRS synthesized successfully.");
    } catch (err) {
      alert("Synthesis failed.");
    } finally {
      setIsGenerating(false);
    }
  };
  return (
    <div className="grid grid-cols-12 gap-6 h-full">
      <div className="col-span-12 lg:col-span-9 bg-white rounded-3xl border border-slate-200 overflow-hidden shadow-sm flex flex-col">
         <div className="px-6 py-4 bg-slate-50/50 border-b border-slate-100 flex items-center justify-between">
            <div className="flex gap-4">
               <button className="pb-2 text-sm font-bold border-b-2 border-blue-600 text-blue-600">Hardware Requirements (HRS)</button>
               <button className="pb-2 text-sm font-bold text-slate-400 border-b-2 border-transparent hover:text-slate-600">Architectural Block Diagram</button>
            </div>
            <div className="flex items-center gap-3">
               <button 
                onClick={handleGenerate}
                disabled={isGenerating}
                className="flex items-center gap-2 px-4 py-1.5 bg-blue-600 text-white rounded-xl text-xs font-bold hover:bg-blue-500 transition-all shadow-md disabled:opacity-50"
               >
                {isGenerating ? <Activity className="animate-spin" size={12} /> : <Zap size={12} />}
                Synthesize HRS
               </button>
               <div className="flex items-center gap-2 px-3 py-1.5 bg-emerald-50 text-emerald-600 rounded-lg text-[10px] font-black uppercase ring-1 ring-emerald-100">
                  <CheckCircle2 size={12} />
                  {generatedDoc ? 'Draft Ready' : 'Synced'}
               </div>
            </div>
         </div>
         
         <div className="flex-1 overflow-y-auto p-8 bg-white/20">
            <div className="max-w-4xl mx-auto space-y-8">
               <div className="flex items-center justify-between border-b border-slate-100 pb-6 mb-8">
                  <h2 className="text-3xl font-black text-slate-900 tracking-tight">Hardware Requirements Specification (HRS)</h2>
                  <div className="text-[10px] font-black text-slate-400 uppercase tracking-widest bg-slate-50 px-3 py-1 rounded-lg">
                    {generatedDoc ? `DOC-HRS-${generatedDoc.id.slice(-4)}` : 'Draft ID: ARCH-V3-HRS'}
                  </div>
               </div>

               {generatedDoc ? (
                  <div className="prose prose-slate max-w-none prose-headings:text-slate-900 prose-headings:font-black prose-p:font-medium prose-table:border prose-table:rounded-xl">
                     <ReactMarkdown>{generatedDoc.content}</ReactMarkdown>
                  </div>
               ) : (
                  <div className="space-y-4">
                    <RequirementCard 
                      id="HRS-1.1" 
                      title="Main Power Converter" 
                      desc="Input voltage range 18V-32V DC. Nominal efficiency >92%." 
                      status="Active" 
                    />
                    <RequirementCard 
                      id="HRS-1.2" 
                      title="Signal Integrity" 
                      desc="Differential pairs for 10Gbps SerDes shall have 100-ohm impedance matching." 
                      status="Reviewing" 
                    />
                     <RequirementCard 
                      id="HRS-2.0" 
                      title="Thermal Dissipation" 
                      desc="Passive cooling shall handle up to 45W at peak load within 60C ambient." 
                      status="Active" 
                    />
                  </div>
               )}

              <div className="p-6 bg-slate-50 border border-slate-100 rounded-3xl">
                <h4 className="font-bold mb-4 flex items-center gap-2">
                  <Grid size={18} className="text-blue-600" />
                  Block Diagram Extraction
                </h4>
                <div className="aspect-video bg-white border border-slate-200 rounded-2xl flex items-center justify-center text-slate-300 font-mono text-sm relative overflow-hidden">
                   <div className="absolute inset-0 opacity-10 bg-[radial-gradient(#3b82f6_1px,transparent_1px)] [background-size:16px_16px]"></div>
                   <div className="flex flex-col items-center">
                     <p>Vision LLM Analysis Layer</p>
                     <p className="text-xs">No diagram uploaded yet</p>
                   </div>
                </div>
              </div>
           </div>
        </div>
      </div>

      <div className="col-span-12 lg:col-span-3 flex flex-col gap-6">
        <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm">
           <h3 className="font-bold text-lg mb-4 flex items-center gap-2">
             <Settings2 size={20} className="text-blue-600" />
             Hardware Ops
           </h3>
           <div className="space-y-2">
             <button className="w-full btn btn-primary py-3 text-sm">Validate HRS Integrity</button>
             <button className="w-full btn btn-outline py-3 text-sm">Update ICD Baseline</button>
           </div>
        </div>

        <div className="flex-1 bg-blue-600 rounded-3xl p-6 text-white text-center flex flex-col items-center justify-center shadow-lg relative overflow-hidden">
           <div className="absolute top-0 right-0 p-4 opacity-10"><Zap size={100} /></div>
           <Zap className="mb-4 text-blue-200" size={48} />
           <h4 className="text-xl font-bold mb-2">Auto-Trace</h4>
           <p className="text-xs text-blue-100 mb-6 px-4">84% of hardware requirements are currently covered by downstream component specs.</p>
           <button className="px-6 py-3 bg-white text-blue-600 font-bold rounded-xl text-sm shadow-sm hover:bg-blue-50 transition-all">Generate CDR Matrix</button>
        </div>
      </div>
    </div>
  );
}

function RequirementCard({ id, title, desc, status }) {
  return (
    <div className="p-5 border border-slate-100 rounded-2xl bg-white hover:border-blue-200 transition-all cursor-pointer group hover:shadow-md">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[10px] font-black text-blue-600 uppercase tracking-widest px-2 py-1 bg-blue-50 rounded-md">{id}</span>
        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${status === 'Active' ? 'bg-green-100 text-green-600' : 'bg-amber-100 text-amber-600'}`}>
          {status}
        </span>
      </div>
      <h4 className="font-bold text-slate-800 mb-1 group-hover:text-blue-600 transition-colors">{title}</h4>
      <p className="text-sm text-slate-500 leading-relaxed">{desc}</p>
    </div>
  );
}
