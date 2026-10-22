import React from 'react'

export default function Settings() {
  return (
    <div className="flex flex-col gap-6 p-6">
      {/* Header */}
      <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-outline-variant/20 pb-4">
        <div>
          <h1 className="text-headline-md font-headline-md text-on-surface font-semibold">Settings</h1>
          <p className="text-body-sm font-body-sm text-on-surface-variant">System configuration and preferences</p>
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Backend Connection */}
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-4">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold flex items-center gap-2">
            <span className="material-symbols-outlined text-base text-primary">hub</span>
            Backend Connection
          </h2>
          <div className="flex flex-col gap-3">
            {[
              { label: 'API Host', value: 'localhost', type: 'text' },
              { label: 'API Port', value: '8000', type: 'number' },
            ].map(({ label, value, type }) => (
              <div key={label} className="flex flex-col gap-1">
                <label className="text-label-sm font-label-sm text-outline">{label}</label>
                <input
                  defaultValue={value}
                  type={type}
                  className="bg-surface-container border border-outline-variant/30 rounded-lg px-3 py-2 text-body-sm font-body-sm text-on-surface focus:outline-none focus:border-primary/50"
                />
              </div>
            ))}
          </div>
        </div>

        {/* Appearance */}
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-4">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold flex items-center gap-2">
            <span className="material-symbols-outlined text-base text-secondary">palette</span>
            Appearance
          </h2>
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-body-sm font-body-sm text-on-surface">Dark Mode</p>
                <p className="text-label-sm font-label-sm text-outline">Always on (AERIS default)</p>
              </div>
              <div className="w-10 h-5 rounded-full bg-primary flex items-center justify-end px-0.5">
                <div className="w-4 h-4 rounded-full bg-surface"></div>
              </div>
            </div>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-body-sm font-body-sm text-on-surface">Animations</p>
                <p className="text-label-sm font-label-sm text-outline">Smooth transitions enabled</p>
              </div>
              <div className="w-10 h-5 rounded-full bg-primary flex items-center justify-end px-0.5">
                <div className="w-4 h-4 rounded-full bg-surface"></div>
              </div>
            </div>
          </div>
        </div>

        {/* NLP Settings */}
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-4">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold flex items-center gap-2">
            <span className="material-symbols-outlined text-base text-tertiary">translate</span>
            NLP & Language
          </h2>
          <div className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <label className="text-label-sm font-label-sm text-outline">Primary Language</label>
              <select className="bg-surface-container border border-outline-variant/30 rounded-lg px-3 py-2 text-body-sm font-body-sm text-on-surface focus:outline-none">
                <option>English (en)</option>
                <option>Tamil (ta)</option>
                <option>Bilingual (en + ta)</option>
              </select>
            </div>
          </div>
        </div>

        {/* Voice Settings */}
        <div className="bg-surface-container-low/60 border border-outline-variant/20 rounded-xl p-4 flex flex-col gap-4">
          <h2 className="text-headline-sm font-headline-sm text-on-surface font-semibold flex items-center gap-2">
            <span className="material-symbols-outlined text-base text-primary">mic</span>
            Voice Runtime
          </h2>
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-body-sm font-body-sm text-on-surface">Voice Activation</p>
                <p className="text-label-sm font-label-sm text-outline">Wake word detection</p>
              </div>
              <div className="w-10 h-5 rounded-full bg-surface-container-high border border-outline-variant/30 flex items-center px-0.5">
                <div className="w-4 h-4 rounded-full bg-outline"></div>
              </div>
            </div>
            <div className="flex flex-col gap-1">
              <label className="text-label-sm font-label-sm text-outline">TTS Voice</label>
              <select className="bg-surface-container border border-outline-variant/30 rounded-lg px-3 py-2 text-body-sm font-body-sm text-on-surface focus:outline-none">
                <option>System Default</option>
                <option>pyttsx3 (local)</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Save Button */}
      <div className="flex gap-3">
        <button className="px-6 py-2 bg-primary text-surface rounded-lg text-label-sm font-label-sm font-semibold hover:bg-primary-fixed-dim transition-colors">
          Save Settings
        </button>
        <button className="px-6 py-2 text-on-surface-variant hover:text-on-surface text-label-sm font-label-sm transition-colors">
          Reset to Defaults
        </button>
      </div>
    </div>
  )
}
