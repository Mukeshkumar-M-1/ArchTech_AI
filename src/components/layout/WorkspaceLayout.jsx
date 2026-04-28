import React from 'react';
import { NavLink, Outlet, useParams } from 'react-router-dom';
import { 
  BarChart3, 
  Cpu, 
  Code2, 
  Settings, 
  ChevronRight, 
  FileText, 
  LogOut,
  Layers,
  Bell,
  Search
} from 'lucide-react';
import { motion } from 'framer-motion';

export default function WorkspaceLayout({ project }) {
  const { workspaceType } = useParams();

  const navItems = [
    { id: 'system', label: 'System Architecture', icon: Layers, path: '/workspace/system', color: 'bg-blue-100 text-blue-600' },
    { id: 'hardware', label: 'Hardware HRS', icon: Cpu, path: '/workspace/hardware', color: 'bg-indigo-100 text-indigo-600' },
    { id: 'software', label: 'Software SRS/SDD', icon: Code2, path: '/workspace/software', color: 'bg-violet-100 text-violet-600' },
    { id: 'traceability', label: 'Bi-Traceability', icon: BarChart3, path: '/workspace/traceability', color: 'bg-emerald-100 text-emerald-600' },
  ];

  return (
    <div className="app-container">
      {/* Premium Sidebar */}
      <aside className="sidebar">
        <div className="logo-container">
          <div className="logo-box">A</div>
          <div className="flex flex-col">
            <span className="font-extrabold text-lg tracking-tighter text-slate-900 leading-tight">ArchTech AI</span>
            <span className="text-[10px] uppercase tracking-[0.2em] font-black text-slate-400">Systems Core</span>
          </div>
        </div>

        <div className="nav-group">
          <p className="nav-label">Domains / Workspaces</p>
          {navItems.map((item) => (
            <NavLink
              key={item.id}
              to={item.path}
              className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
            >
              <div className={`p-2 rounded-lg ${item.color}`}>
                <item.icon size={18} />
              </div>
              <span className="flex-1">{item.label}</span>
              <ChevronRight size={14} className="opacity-40" />
            </NavLink>
          ))}
        </div>

        <div className="mt-auto">
          <div className="p-5 bg-white rounded-2xl border border-slate-100 shadow-sm mb-6">
            <p className="text-[10px] font-black text-slate-300 uppercase tracking-widest mb-2">Authenticated Session</p>
            <div className="font-bold text-sm text-slate-700 truncate">{project?.name || 'Gateway Node B'}</div>
            <div className="text-xs font-mono text-blue-500 mt-1">{project?.id || 'ARCH-2026-X1'}</div>
          </div>
          
          <div className="flex items-center gap-2">
            <button className="flex-1 flex items-center justify-center gap-2 py-3 px-4 bg-slate-900 text-white rounded-xl text-xs font-bold hover:bg-slate-800 transition-colors">
              <LogOut size={14} />
              Sign Out
            </button>
            <button className="p-3 bg-white border border-slate-100 rounded-xl text-slate-400 hover:text-slate-600 transition-colors">
              <Settings size={18} />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Stage */}
      <main className="main-stage">
        <div className="mesh-bg"></div>
        
        {/* Global Header */}
        <header className="flex items-center justify-between mb-12">
          <div className="flex flex-col">
             <div className="flex items-center gap-2 text-[10px] text-slate-400 font-black uppercase tracking-[0.2em] mb-1">
               <div className="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse"></div>
               Live Workspace / {workspaceType}
             </div>
             <h2 className="text-slate-900 capitalize font-extrabold">{workspaceType} Engineering</h2>
          </div>

          <div className="flex items-center gap-6">
            <div className="relative hidden md:block">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={16} />
              <input 
                type="text" 
                placeholder="Search requirements..." 
                className="bg-slate-50 border border-slate-100 py-2.5 pl-10 pr-4 rounded-xl text-sm font-medium focus:outline-none focus:ring-2 focus:ring-blue-100 w-64 transition-all"
              />
            </div>
            
            <button className="relative p-2.5 bg-white border border-slate-100 rounded-xl text-slate-500 hover:bg-slate-50 transition-colors">
              <Bell size={20} />
              <span className="absolute top-2 right-2 w-2 h-2 bg-red-500 rounded-full border-2 border-white"></span>
            </button>

            <div className="flex items-center gap-3 pl-6 border-l border-slate-100">
               <div className="text-right">
                  <div className="text-sm font-bold text-slate-900">Felix Arch</div>
                  <div className="text-[10px] font-bold text-blue-500 uppercase">Lead Architect</div>
               </div>
               <div className="w-12 h-12 rounded-2xl bg-indigo-600 border-4 border-indigo-50 shadow-lg overflow-hidden">
                  <img src="https://api.dicebear.com/7.x/avataaars/svg?seed=Felix&backgroundColor=6366f1" alt="avatar" />
               </div>
            </div>
          </div>
        </header>

        {/* Content View */}
        <motion.div 
          key={workspaceType}
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
          className="h-[calc(100vh-180px)] min-h-0"
        >
          <Outlet />
        </motion.div>
      </main>
    </div>
  );
}
