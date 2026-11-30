import {readFileSync} from 'node:fs';
import {defineConfig} from 'vite';

export default defineConfig({
  publicDir:false,
  server:{proxy:{'/api':{target:'http://127.0.0.1:4187',changeOrigin:true,configure(proxy){proxy.on('proxyReq',(forwarded,request)=>{if(request.headers.origin==='http://'+request.headers.host)forwarded.setHeader('origin','http://127.0.0.1:4187');});}}}},
  esbuild:{jsx:'automatic'},
  build:{outDir:'dist/vercel',target:'esnext'},
  plugins:[{
    name:'corporate-lakehouse-react-entry',
    transformIndexHtml:{
      order:'pre',
      handler(html){return html.replace('src="/views.mjs"','src="/react-workspace.tsx"')}
    },
    configureServer(server){
      server.middlewares.use('/cloudera.png',(_req,res)=>{
        res.setHeader('Content-Type','image/png');
        res.end(readFileSync(new URL('./cloudera.png',import.meta.url)));
      });
    },
    generateBundle(){
      this.emitFile({type:'asset',fileName:'cloudera.png',source:readFileSync(new URL('./cloudera.png',import.meta.url))});
    }
  }]
});
