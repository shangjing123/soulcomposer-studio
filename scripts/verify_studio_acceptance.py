"""Run browser acceptance with a failing exit status even when CLI reports errors as text."""
import json
import os
from pathlib import Path
import subprocess
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'output/playwright'
SESSION='phase3-final'


def run(*args, log):
    result=subprocess.run([str(ROOT/'scripts/playwright.sh'),f'-s={SESSION}',*args],cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (OUTPUT/log).write_text(result.stdout)
    if result.returncode or '### Error' in result.stdout:
        raise RuntimeError(f'{log}: {result.stdout[-1800:]}')
    return result.stdout


def main():
    with urlopen('http://127.0.0.1:3000/api/v1/health',timeout=10) as response:
        if json.load(response).get('mock_mode') is not True:
            raise SystemExit('验收脚本只允许在 Mock 模式运行，已停止。')
    OUTPUT.mkdir(parents=True,exist_ok=True)
    runtime=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin'
    env=os.environ.copy()
    if (runtime/'node').exists():env['PATH']=str(runtime)+os.pathsep+env['PATH']
    for source,target in [('studio-dsp-check.ts','phase3-dsp-check.js'),('studio-audio-lifecycle.ts','phase3-audio-lifecycle.js')]:
        subprocess.run([str(ROOT/'frontend/node_modules/.bin/esbuild'),str(ROOT/'scripts'/source),'--bundle','--platform=browser','--format=iife','--outfile='+str(OUTPUT/target)],env=env,cwd=ROOT,check=True,capture_output=True)
    run('open','http://127.0.0.1:3000/','--config','.playwright/cli.config.json',log='phase3-final-open.log')
    evidence={}
    try:
        for name in ['core','studio','studio-reload','studio-races','studio-audio']:
            output=run('run-code','--filename',f'scripts/playwright-{name}.js',log=f'phase3-final-{name}.log')
            if '### Result\n' not in output:raise AssertionError(f'{name}: missing result')
            result=json.loads(output.split('### Result\n',1)[1].split('\n### ',1)[0].strip())
            evidence[name]=result
            print(f'{name}: PASS',flush=True)
        (OUTPUT/'phase3-final-evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    finally:
        run('close',log='phase3-final-close.log')
    print('5 browser acceptance groups passed',flush=True)


if __name__=='__main__':main()
