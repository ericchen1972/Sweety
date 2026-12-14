import {useEffect, useId, useState} from 'react';
import {RefreshCw} from 'lucide-react';
import {api, type ModelList} from './api';
import type {Copy} from './i18n';

interface Props {
  provider: 'openai' | 'sweety';
  apiKey: string;
  model: string;
  onChange: (value: string) => void;
  copy: Copy;
}

export function ModelPicker({provider, apiKey, model, onChange, copy}: Props) {
  const id = useId();
  const [manual, setManual] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [list, setList] = useState<ModelList | null>(null);
  const key = apiKey.trim();

  useEffect(() => {
    setList(null);
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const data = await api.listModels(provider, key, controller.signal);
        if (!controller.signal.aborted) setList(data);
      } catch {
        if (!controller.signal.aborted) setList({status: 'unavailable', models: []});
      }
    }, key ? 800 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [provider, key, refresh]);

  const options = list?.models ?? [];
  const hints = {
    suggested: copy.modelSuggested, live: copy.modelLive, denied: copy.modelDenied,
    unavailable: copy.modelUnavailable, loading: copy.modelLoading,
  };
  return <div className="min-w-0">
    <label htmlFor={id} className="mb-2 block text-sm font-medium">{copy.model}</label>
    <div className="flex items-center gap-2">
      {manual ? <>
        <input id={id} className="form-input min-w-0" required value={model}
          onChange={e => onChange(e.target.value)} autoComplete="off"/>
        <button type="button" className="secondary-button shrink-0"
          onClick={() => setManual(false)}>{copy.modelList}</button>
      </> : <>
        <select id={id} className="form-input min-w-0" value={model} required
          onChange={e => e.target.value === '__manual__' ? setManual(true) : onChange(e.target.value)}>
          {!model && <option value="" disabled>{copy.model}</option>}
          {model && !options.includes(model) && <option value={model}>{model}</option>}
          {options.map(name => <option value={name} key={name}>{name}</option>)}
          <option value="__manual__">{copy.modelManual}</option>
        </select>
        <button type="button" aria-label={copy.modelRefresh} title={copy.modelRefresh}
          className="icon-button shrink-0 disabled:opacity-50" disabled={!key || !list}
          onClick={() => setRefresh(n => n + 1)}>
          <RefreshCw size={16} className={list ? '' : 'animate-spin'}/>
        </button>
      </>}
    </div>
    <p role="status" className="mt-2 text-xs leading-5 text-slate-500 dark:text-zinc-400">
      {hints[list?.status ?? 'loading']}
    </p>
  </div>;
}
