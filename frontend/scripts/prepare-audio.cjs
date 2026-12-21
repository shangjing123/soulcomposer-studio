// Serve the pinned, self-contained upstream processor from the same origin.
const fs=require('node:fs');
const path=require('node:path');
const {createRequire}=require('node:module');
const root=path.resolve(__dirname,'..');
const resolve=createRequire(path.join(root,'package.json'));
const dest=path.join(root,'public/audio');fs.mkdirSync(dest,{recursive:true});
fs.copyFileSync(resolve.resolve('@soundtouchjs/audio-worklet/processor'),path.join(dest,'soundtouch-processor.js'));
fs.copyFileSync(path.join(path.dirname(resolve.resolve('@soundtouchjs/audio-worklet/package.json')),'LICENSE'),path.join(dest,'SOUNDTOUCH-LICENSE.txt'));
