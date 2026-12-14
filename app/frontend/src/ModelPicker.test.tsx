import {expect, it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {ModelPicker} from './ModelPicker';
import {getCopy} from './i18n';

it('retains a custom model while loading and keeps the API key out of the picker', () => {
  const html = renderToStaticMarkup(<ModelPicker provider="openai" apiKey="private-value" model="custom-id"
    onChange={()=>{}} copy={getCopy('zh-TW')}/>);
  expect(html).toContain('<select');
  expect(html).toContain('custom-id');
  expect(html).toContain('手動輸入');
  expect(html).not.toContain('private-value');
});
