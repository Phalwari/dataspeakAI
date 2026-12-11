var DataSpeakAIWidget=(function(e){Object.defineProperty(e,Symbol.toStringTag,{value:`Module`});var t,n,r,i,a,o,s,c,l,u,d=Symbol.for(`pv`),f={},p=[],m=/^m(i|n|o|s|text|space)$/,h=Array.isArray,g=p.slice,_=Object.assign;function v(e){e&&e.parentNode&&e.remove()}function y(e,t,n){var r,i,a,o={},s=arguments.length;for(a in t)a==`key`?r=t[a]:a==`ref`&&typeof e!=`function`?i=t[a]:o[a]=t[a];return s>2&&(o.children=s>3?g.call(arguments,2):n),b(e,o,r,i,null)}function b(e,r,i,a,o){var s={type:e,props:r,key:i,ref:a,__k:null,__:null,__b:0,__e:null,__c:null,constructor:d,__v:o||++n,__i:-1,__u:0};return!o&&t.vnode&&t.vnode(s),s}function x(e){return e.children}function S(e,t){this.props=e,this.context=t,this.__g=0}function C(e,t){if(t!=null){for(var n;t<e.__k.length;t++)if((n=e.__k[t])&&n.__e)return n.__e;if(typeof e.type!=`function`||e.props.__P)return null}return e.__&&C(e.__,e.__i+1)}function w(e){(8&e.__g||(e.__g|=8,r.push(e),a++))&&i==t.debounceRendering||((i=t.debounceRendering)||queueMicrotask)(T)}function T(){try{for(var e,n,s,c,l,u,f,p=1;r.length;)if(t.__k&&t.__k(),r.length>p&&r.sort(o),e=r.shift(),p=r.length,e&&8&e.__g&&(l=e.__P)&&(c=(n=e.__v).__e,u=[],f=[],(s=_({constructor:d},n)).__v=n.__v+1,t.vnode&&t.vnode(s),N(l,s,n,e.__n,l.namespaceURI,32&n.__u?[c]:null,u,c||C(n),32&n.__u,f),s.__v=n.__v,s.__.__k[s.__i]=s,I(u,s,f),n.__=n.__e=null,s.__e!=c))for(;(s=s.__)&&s.__c&&!s.props.__P;)s.__e=null,s.__k.some(function(e){return e&&(s.__e=e.__e)})}finally{(a=r.length)&&(i||queueMicrotask)(T)}}function E(e,t,n,r,i,a,o,s,c,l,u){var d,m,g,_,v,y,b,x=r.__k||p;for(h(t)||(t=[t]),c=D(n,t,x,c,y=t.length),d=0;d<y;d++)(g=n.__k[d])!=null&&(m=~g.__i&&x[g.__i]||f,g.__i=d,b=N(e,g,m,i,a,o,s,c,l,u),_=g.__e,(m.ref!=g.ref||8&m.__u)&&(m.ref&&R(m.ref,null,g,m),g.ref&&u.push(g.ref,g.__c||_,g)),v||=_,!(4&g.__u)||g.__v&&c&&c==m.__e&&typeof g.type==`function`?typeof g.type==`function`&&b!==void 0?c=b:_&&(c=_.nextSibling):c=O(g,c,e,!m.__v),m.__&&(m.__=m.__e=null),g.__u&=-21);return n.__e=v,c}function D(e,t,n,r,i){var a,o,s,c,l,u,f,p,m,g=n.length,_=g,v=0,y=0,S=e.__k=Array(i);for(a=0;a<i;a++)(o=t[a])!=null&&typeof o!=`boolean`&&typeof o!=`function`?(typeof o!=`object`||o.constructor===String?o=S[a]=b(null,o):h(o)?o=S[a]=b(x,{children:o}):o.constructor===d&&o.__b?o=S[a]=b(o.type,o.props,o.key,o.ref,o.__v):S[a]=o,c=a+v,o.__=e,o.__b=e.__b+1,s=null,~(l=o.__i=k(o,n,c,_))&&(_--,(s=n[l])&&(s.__u|=2)),s&&s.__v?(o.__u|=16,l==c-1?v--:l==c+1?v++:l!=c&&(l>c?v--:v++,y=1)):(~l||(i>g?v--:i<g&&v++),typeof o.type!=`function`&&(o.__u|=4))):S[a]=null;if(y){for(u=[],f=[],a=0;a<i;a++)if((o=S[a])&&16&o.__u){for(v=0,p=u.length;v<p;)u[m=v+p>>1]<o.__i?v=m+1:p=m;u[v]=o.__i,f[a]=v+1}for(v=u.length;a--;)f[a]&&(f[a]==v?v--:S[a].__u|=4)}if(_)for(a=0;a<g;a++)!(s=n[a])||2&s.__u||(s.__e==r&&(r=C(s)),z(s,s));return r}function O(e,t,n,r){var i,a,o,s,c;if(typeof e.type==`function`){if(e.props.__P)return t;if(i=e.__k)for(a=0;a<i.length;a++)(o=i[a])&&(o.__=e,t=O(o,t,n,!1));return t}for(t&&!t.parentNode&&(t=C(e))&&!t.parentNode&&(t=null),s=e.__e,c=t;c&&c.nodeType==8;)c=c.nextSibling;for(s!=c&&(!r&&n.moveBefore&&s.parentNode?n.moveBefore(s,t):n.insertBefore(s,t||null)),t=s;(t&&=t.nextSibling)&&t.nodeType==8&&!t.data.startsWith(`$s`););return t}function k(e,t,n,r){var i,a=e.key,o=e.type,s=t[n],c=s&&!(2&s.__u);if(s===null&&a==null||c&&a==s.key&&o==s.type)return n;if(r>+!!c){for(i=n-1;i>=0;i--)if((s=t[i])&&!(2&s.__u)&&a==s.key&&o==s.type)return i;for(i=n+1;i<t.length;i++)if((s=t[i])&&!(2&s.__u)&&a==s.key&&o==s.type)return i}return-1}function A(e,t,n){n??=``,t[0]==`-`?e.setProperty(t,n):e[t]=n}function j(e,t,n,r,i){var a,o;if(t==`style`){if(typeof n==`string`)e.style.cssText=n;else{if(typeof r==`string`&&(e.style.cssText=r=``),r)for(t in r)n&&t in n||A(e.style,t);if(n)for(t in n)r&&n[t]===r[t]||A(e.style,t,n[t])}}else if(t[0]==`o`&&t[1]==`n`)typeof n!=`function`&&(n=null),(e.__e||={})[t]=n,n&&typeof r==`function`||(o=u[t]||(u[t]=M(t)),(e.__a||={})[t]=l,a=t!=(t=t.replace(c,`$1`)),(t=t.slice(2))[0]<`a`&&(t=t.toLowerCase()),n?e.addEventListener(t,o,a):e.removeEventListener(t,o,a));else{if(i==`http://www.w3.org/2000/svg`)t=t.replace(/xlink(H|:h)/,`h`).replace(/sName$/,`s`);else if(t!=`width`&&t!=`height`&&t!=`href`&&t!=`list`&&t!=`form`&&t!=`tabIndex`&&t!=`download`&&t!=`rowSpan`&&t!=`colSpan`&&t!=`role`&&t!=`popover`&&t in e)try{e[t]=n??``;return}catch{}if(typeof n==`function`)return;n==null||!1===n&&t[4]!=`-`?e.removeAttribute(t):e.setAttribute(t,t==`popover`&&n==1?``:n)}}function M(e){return function(n){var r=this.__e;if(r){if(r=r[e],n[s]==null)n[s]=l++;else if(n[s]<this.__a[e])return;return r(t.event?t.event(n):n)}}}function N(e,n,r,i,a,o,s,c,l,u){var f,m,h,g,y,b,w,T,D,O,k,A,j,M,N,I,R,V,H=n.type;if(n.constructor!==d)return null;128&r.__u&&(l=32&r.__u,f=r.__c.__z)&&(n.__u|=l,m=o=[],f.nodeType==8?c=P(f,o):o.push(f),c=o[0]||c),(f=t.__b)&&f(n);e:if(typeof H==`function`){h=s.length;try{if(T=n.props,D=(f=H.prototype)&&f.render,O=(f=H.contextType)&&i[f.__c],k=f?O?O.props.value:f.__:i,(g=r.__c)?(n.__c=g,2&g.__g&&(g.__g|=1)):(D?n.__c=g=new H(T,k):(n.__c=g=new S(T,k),g.constructor=H,g.render=B),O&&O.sub(g),g.state||(g.state={}),g.__n=i,g.__g|=8,g.__h=[],g.__k=[]),D&&(g.__s||(g.__s=g.state),H.getDerivedStateFromProps&&(g.__s==g.state&&(g.__s=_({},g.__s)),_(g.__s,H.getDerivedStateFromProps(T,g.__s)))),y=g.props,b=g.state,g.__v=n,r.__c){if(T!==y&&D&&!H.getDerivedStateFromProps&&g.componentWillReceiveProps&&g.componentWillReceiveProps(T,k),n.__v==r.__v&&!(8&g.__g)||!(4&g.__g)&&g.shouldComponentUpdate&&!1===g.shouldComponentUpdate(T,g.__s,k)){n.__v!=r.__v&&(g.props=T,g.state=g.__s,g.__g&=-9),n.__e=r.__e,n.__k=r.__k,n.__k.some(function(e){e&&(e.__=n)}),p.push.apply(g.__h,g.__k),g.__k=[],g.__h.length&&s.push(g),c=C(r);break e}g.componentWillUpdate&&g.componentWillUpdate(T,g.__s,k),D&&g.componentDidUpdate&&g.__h.push(function(){g.componentDidUpdate(y,b,w)})}else D&&!H.getDerivedStateFromProps&&g.componentWillMount&&g.componentWillMount(),D&&g.componentDidMount&&g.__h.push(g.componentDidMount);g.context=k,g.props=T,g.__P=e,g.__g&=-5,A=t.__r,j=D?1:25;do g.__g&=-9,A&&A(n),f=g.render(g.props,g.state=g.__s,g.context);while(8&g.__g&&--j);D&&(p.push.apply(g.__h,g.__k),g.__k=[]),g.state=g.__s,g.getChildContext&&(i=_({},i,g.getChildContext())),D&&r.__c&&g.getSnapshotBeforeUpdate&&(w=g.getSnapshotBeforeUpdate(y,b)),M=f&&f.type===x&&f.key==null?f.props.children:f,T.__P&&(f=c,a=(e=T.__P).namespaceURI,l=o=null,r.props&&r.props.__P!=e&&(r.__k.some(function(e){e&&z(e,e)}),r.__k=null),c=r.__k&&C(r,0)),c=E(e,M,n,r,i,a,o,s,c,l,u),T.__P&&(n.__e=null,c=f),n.__u&=-161,m&&m.some(v),g.__h.length&&s.push(g),1&g.__g&&(g.__g&=-4)}catch(e){if(s.length=h,n.__v=null,l||o){if(e&&e.then){if(n.__u|=128|l,o){for(~(R=o.indexOf(c||void 0))||(R=o.length);(V=o[R-1])&&V.nodeType==8;)R--;for(;R<o.length;R++)if(V=o[R]){if(o[R]=null,N){if(V==I)break}else{if(V.nodeType!=8)break;V.data.startsWith(`$s`)&&(I=P(N=V))}}}if(!N){for(;c&&c.nodeType==8&&c.nextSibling;)c=c.nextSibling;N=c}(f=P(N=n.__c.__z||(n.__c.__z=N)))?(n.__e=N,c=f):n.__e=c,c&&=c.nextSibling}else o&&o.some(v)}else n.__e=r.__e;n.__k||=r.__k||[],n.__k.some(function(e){e&&(e.__=n)}),e&&e.then||F(n),(f=r.__c)&&f.__v!=n&&((n.__c=f).__v=n),t.__e(e,n,r)}}else c=n.__e=L(r.__e,n,r,i,a,o,s,l,u,e);return(f=t.diffed)&&f(n),c}function P(e,t){if(e&&e.nodeType==8&&e.data.startsWith(`$s`))for(var n=1;e=e.nextSibling;){if(e.nodeType==8){if(e.data.startsWith(`$s`))n++;else if(e.data.startsWith(`/$s`)&&!--n)return e}t&&t.push(e)}}function F(e){e&&(e.__c&&(e.__c.__g|=4),e.__k&&e.__k.some(F))}function I(e,n,r){for(var i=0;i<r.length;)R(r[i++],r[i++],r[i++]);t.__c&&t.__c(n,e),e.some(function(n){try{e=n.__h,n.__h=[],e.some(function(e){e.call(n)})}catch(e){t.__e(e,n.__v)}})}function L(e,n,r,i,a,o,s,c,l,u){var d,p,h,_,y,b,x,S,w=r.props||f,T=n.props,D=n.type;if(D==`svg`?a=`http://www.w3.org/2000/svg`:D==`math`?a=`http://www.w3.org/1998/Math/MathML`:a||=`http://www.w3.org/1999/xhtml`,o){for(d=0;d<o.length;d++)if((y=o[d])&&(D?y.localName==D:y.nodeType==3)){e=y,o[d]=null;break}}if(!e){if(S=u.ownerDocument||document,!D)return S.createTextNode(T);e=S.createElementNS(a,D,T.is?T:u),c&&=(t.__m&&t.__m(n,o),!1),o=null}if(D){if(u=D==`template`&&e.content||e,o=D==`textarea`&&T.defaultValue!=null?null:o&&g.call(u.childNodes),!c&&o)for(w={},d=0;d<e.attributes.length;d++)w[(y=e.attributes[d]).name]=y.value;for(d in w)y=w[d],d==`dangerouslySetInnerHTML`?h=y:d==`children`||d in T||d==`value`&&`defaultValue`in T||d==`checked`&&`defaultChecked`in T||j(e,d,null,y,a);for(d in T)y=T[d],d==`children`?_=y:d==`dangerouslySetInnerHTML`?p=y:d==`value`?b=y:d==`checked`?x=y:c&&typeof y!=`function`||w[d]===y||j(e,d,y,w[d],a);p?(c||h&&(p.__html==h.__html||p.__html==e.innerHTML)||(e.innerHTML=p.__html),n.__k=[]):(h&&(e.textContent=``),(D==`foreignObject`||a==`http://www.w3.org/1998/Math/MathML`&&m.test(D))&&(a=`http://www.w3.org/1999/xhtml`),E(u,_,n,r,i,a,o,s,o?o[0]:r.__k&&C(r,0),c,l),o&&o.some(v)),c&&D!=`textarea`||(d=`value`,D==`progress`&&b==null?e.removeAttribute(d):b==null||b===e[d]&&(D!=`progress`||b)||j(e,d,b,w[d],a),d=`checked`,x!=null&&x!=e[d]&&j(e,d,x,w[d],a))}else w===T||c&&e.data==T||(e.data=T);return e}function R(e,n,r,i){try{typeof e==`function`?n?n.__x=e(n)||1:(i&&=i.__c||i.__e)&&(n=i.__x)&&(i.__x=null,typeof n==`function`?n():e(null)):e.current=n}catch(e){t.__e(e,r)}}function z(e,n,r){var i,a,o,s;if(t.unmount&&t.unmount(e),!(i=e.ref)||i.current&&i.current!=e.__e||R(i,null,n,e),i=e.__c){if(i.componentWillUnmount)try{i.componentWillUnmount()}catch(e){t.__e(e,n)}i.__P=i.__n=null}if(i=e.__k)for(s=0;s<i.length;s++)i[s]&&z(i[s],n,typeof e.type!=`function`||r&&!e.props.__P);r||((i=e.__c)&&(i=i.__z)&&(a=P(i,o=[]))&&(i==e.__e&&o.some(v),v(a),v(i)),v(e.__e)),e.__e=e.__c=e.__=null}function B(e,t,n){return this.constructor(e,n)}function V(e,n){var r,i,a,o;t.__&&t.__(e,n),n.nodeType==9&&(n=n.documentElement),i=(r=e&&32&e.__u)?null:n.__k,n.__k=b(x,{children:[e]}),a=[],o=[],N(n,n.__k,i||f,f,n.namespaceURI,i?null:n.firstChild?g.call(n.childNodes):null,a,i?i.__e:n.firstChild,r,o),I(a,n.__k,o),n.__k.props.children=null}t={__e:function(e,t,n,r){for(var i,o,s;t=t.__;)if((i=t.__c)&&(t=i.__v)&&!(1&i.__g)){i.__g|=4;try{if((s=(o=i.constructor)&&o.getDerivedStateFromError)&&i.setState(o.getDerivedStateFromError(e)),i.componentDidCatch&&(i.componentDidCatch(e,r||{}),s=1),s&&8&i.__g)return void(i.__g|=2)}catch(t){e=t}}throw a=0,e}},n=0,S.prototype.setState=function(e,t){var n=this.__s;n&&n!=this.state||(n=this.__s=_({},this.state)),typeof e==`function`&&(e=e(_({},n),this.props)),e&&(_(n,e),this.__v&&(t&&this.__k.push(t),w(this)))},S.prototype.forceUpdate=function(e){this.__v&&(this.__g|=4,e&&this.__h.push(e),w(this))},S.prototype.render=x,r=[],a=0,o=function(e,t){return e.__v.__b-t.__v.__b},s=Symbol(),c=/(PointerCapture)$|Capture$/i,l=0,u={};var H=`dataspeak_widget_`,U=new Map;function W(e){if(!e)return null;try{let t=JSON.parse(e);if(!t||typeof t.session_token!=`string`||!t.session_token)return null;let n=Number(t.expires_in);return{sessionToken:t.session_token,expiresAt:Date.now()+(Number.isFinite(n)?n:0)*1e3,tenantId:Number(t.tenant_id),conversationId:Number(t.conversation_id)}}catch{return null}}function ee(e,t){U.set(e,t)}function G(e){return U.get(e)||null}function te(e){let t=G(e);if(t)return t;try{let t=localStorage.getItem(`${H}${e}`);if(!t)return null;let n=JSON.parse(t);return Date.now()>n.expiresAt-6e4?(localStorage.removeItem(`${H}${e}`),null):n}catch{return null}}function ne(e,t){try{localStorage.setItem(`${H}${e}`,JSON.stringify(t))}catch{}}function re(e){try{localStorage.removeItem(`${H}${e}`)}catch{}}function ie(e,t=6e5){return Date.now()>e.expiresAt-t}async function K(e,t,n,r){let i=G(t);if(i){if(Date.now()<i.expiresAt-5e3)return i;throw Error(`Preview session expired. Click Reload to start a new preview.`)}let a=`${e.replace(/\/+$/,``)}/api/widget/session`,o=await fetch(a,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify({public_key:t,conversation_id:n,continuity_token:r})});if(!o.ok){let e=`Failed to initialize session`;try{e=(await o.json()).detail||e}catch{}throw Error(e)}let s=await o.json(),c={sessionToken:s.session_token,expiresAt:Date.now()+s.expires_in*1e3,tenantId:s.tenant_id,conversationId:s.conversation_id,continuityToken:s.continuity_token};return ne(t,c),c}async function ae(e,t,n){if(G(t))return await K(e,t);let r=n||te(t);if(!r)return await K(e,t);if(ie(r))try{return await K(e,t,r.conversationId,r.continuityToken)}catch(n){return console.warn(`[Widget] Proactive session renewal failed, attempting existing session:`,n),Date.now()<r.expiresAt-3e4?r:await K(e,t)}return r}function oe(e,t,n){let r={...e};for(let[e,n]of Object.entries(t))n!=null&&n!==``&&(r[e]=n);return{...r,...n}}async function se(e,t){try{let n=`${e.replace(/\/+$/,``)}/api/widget/config?key=${encodeURIComponent(t)}`,r=G(t),i=await fetch(n,r?{headers:{Authorization:`Bearer ${r.sessionToken}`}}:void 0);if(!i.ok)return{};let a=await i.json();return{themeColor:a.theme_color,widgetTitle:a.widget_title,greetingMessage:a.greeting_message,position:a.position,welcomeDelay:a.welcome_delay,soundEnabled:a.sound_enabled}}catch{return{}}}function ce(e){let t=e.trim();if(!t.startsWith(`data:`))return null;let n=t.slice(5).trim();if(!n||n===`[DONE]`)return null;try{return JSON.parse(n)}catch{return null}}var le=class{buffer=``;feed(e){this.buffer+=e;let t=this.buffer.split(`

`);this.buffer=t.pop()||``;let n=[];for(let e of t){let t=ce(e);t&&n.push(t)}return n}flush(){if(!this.buffer.trim())return[];let e=ce(this.buffer);return this.buffer=``,e?[e]:[]}};async function ue(e,t,n,r,i,a,o,s){let c=`${e.replace(/\/+$/,``)}/api/chat/widget`;try{let e=await fetch(c,{method:`POST`,signal:s,headers:{"Content-Type":`application/json`,Authorization:`Bearer ${t}`,Accept:`text/event-stream`},body:JSON.stringify({query:n,session_token:t,conversation_id:r,stream:!0})});if(e.status===429){let t=e.headers.get(`Retry-After`),n=t?parseInt(t,10):5,r=`Too many requests. Please wait before asking again.`;try{let t=await e.json();t.detail&&(r=t.detail)}catch{}o(r,n);return}if(!e.ok){let t=`Failed to send message`;try{let n=await e.json();n.detail&&(t=n.detail)}catch{}o(t);return}if(!e.body){o(`No response received from assistant`);return}let l=e.body.getReader(),u=new TextDecoder(`utf-8`),d=new le;for(;;){if(s?.aborted){try{await l.cancel()}catch{}return}let{done:e,value:t}=await l.read();if(e)break;let n=u.decode(t,{stream:!0}),c=d.feed(n);for(let e of c){if(e.error){o(e.error);try{await l.cancel()}catch{}return}e.chunk&&i(e.chunk),e.done&&a({conversationId:e.conversation_id||r,messageId:e.message_id,sources:e.sources||[],replacedAnswer:typeof e.replaced_answer==`string`?e.replaced_answer:void 0,guardrailBlocked:e.guardrail_blocked})}}let f=d.flush();for(let e of f){if(e.error){o(e.error);return}e.chunk&&i(e.chunk),e.done&&a({conversationId:e.conversation_id||r,messageId:e.message_id,sources:e.sources||[],replacedAnswer:typeof e.replaced_answer==`string`?e.replaced_answer:void 0,guardrailBlocked:e.guardrail_blocked})}}catch(e){if(e.name===`AbortError`||s?.aborted)return;o(e.message||`Network connection error`)}}function de(e=`#3b82f6`,t=`bottom-right`){let n=t===`bottom-left`,r=n?`bottom: 20px; left: 20px;`:`bottom: 20px; right: 20px;`,i=n?`bottom: 84px; left: 20px;`:`bottom: 84px; right: 20px;`,a=t=>`color-mix(in srgb, ${e} ${t}%, transparent)`,o=`color-mix(in srgb, ${e} 82%, #ffffff)`,s=`color-mix(in srgb, ${e} 78%, #000000)`;return`
:host {
  all: initial;
  position: fixed;
  visibility: visible !important;
  z-index: 2147483647;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 14px;
  line-height: 1.5;
  letter-spacing: normal;
  text-align: left;
  color: #111827;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.dataspeak-container {
  visibility: visible !important;
}

*, *::before, *::after {
  box-sizing: border-box !important;
  margin: 0;
  padding: 0;
  font-family: inherit;
}

@media (prefers-reduced-motion: reduce) {
  .dataspeak-launcher:hover {
    transform: none;
  }
  .dataspeak-typing-dot,
  .dataspeak-dot,
  .dataspeak-msg-row,
  .dataspeak-launcher::after {
    animation: none !important;
  }
  .dataspeak-panel {
    transition: opacity 0.15s ease !important;
  }
  .dataspeak-window {
    transition: opacity 0.15s ease !important;
  }
}

.dataspeak-launcher {
  position: fixed;
  ${r}
  width: 58px;
  height: 58px;
  border-radius: 29px;
  background-color: ${e};
  background-image: linear-gradient(140deg, ${o} 0%, ${e} 45%, ${s} 100%);
  color: #ffffff;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 10px 28px ${a(42)}, 0 2px 6px rgba(15, 23, 42, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  transition: transform 0.25s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.25s ease;
  z-index: 2147483647;
  outline: none;
}

/* A soft attention ring, three pulses only. */
.dataspeak-launcher::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  box-shadow: 0 0 0 0 ${a(45)};
  animation: dataspeak-ring 2.4s ease-out 0.8s 3;
  pointer-events: none;
}

@keyframes dataspeak-ring {
  0% { box-shadow: 0 0 0 0 ${a(45)}; }
  80%, 100% { box-shadow: 0 0 0 16px ${a(0)}; }
}

.dataspeak-launcher:hover {
  transform: translateY(-2px) scale(1.04);
  box-shadow: 0 14px 34px ${a(50)}, 0 3px 8px rgba(15, 23, 42, 0.2), inset 0 1px 0 rgba(255, 255, 255, 0.3);
}

.dataspeak-launcher:focus-visible {
  outline: 3px solid ${a(45)};
  outline-offset: 3px;
}

.dataspeak-launcher svg {
  width: 26px;
  height: 26px;
  fill: currentColor;
  transition: transform 0.25s ease;
}

.dataspeak-panel {
  position: fixed;
  ${i}
  width: 384px;
  max-width: calc(100vw - 32px);
  height: 600px;
  max-height: calc(100dvh - 104px);
  background: #ffffff;
  border-radius: 22px;
  box-shadow: 0 28px 70px rgba(15, 23, 42, 0.24), 0 6px 18px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(15, 23, 42, 0.06);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  z-index: 2147483647;
  opacity: 0;
  visibility: hidden;
  transform: translateY(18px) scale(0.96);
  transform-origin: ${n?`bottom left`:`bottom right`};
  pointer-events: none;
  transition: opacity 0.24s ease, transform 0.32s cubic-bezier(0.16, 1, 0.3, 1), visibility 0.24s;
}

.dataspeak-panel.open {
  opacity: 1;
  visibility: visible;
  transform: translateY(0) scale(1);
  pointer-events: auto;
}

@media (max-width: 480px) {
  .dataspeak-panel {
    top: 0 !important;
    bottom: 0 !important;
    left: 0 !important;
    right: 0 !important;
    width: 100vw !important;
    height: 100dvh !important;
    max-width: 100vw !important;
    max-height: 100dvh !important;
    border-radius: 0 !important;
    border: none !important;
  }
  .dataspeak-launcher {
    ${r}
  }
}

.dataspeak-header {
  position: relative;
  padding: 16px 14px 16px 16px;
  background-color: ${e};
  background-image:
    radial-gradient(120% 160% at 100% 0%, rgba(255, 255, 255, 0.24), rgba(255, 255, 255, 0) 55%),
    linear-gradient(135deg, ${o} 0%, ${e} 50%, ${s} 100%);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}

.dataspeak-header-left {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.dataspeak-avatar {
  width: 38px;
  height: 38px;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.2);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.35), 0 4px 10px rgba(15, 23, 42, 0.12);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 0.02em;
  flex-shrink: 0;
}

.dataspeak-header-title {
  font-weight: 650;
  font-size: 15.5px;
  line-height: 1.25;
  letter-spacing: -0.01em;
}

.dataspeak-header-status {
  font-size: 11.5px;
  opacity: 0.92;
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 2px;
}

.dataspeak-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 4px;
  background-color: #34d399;
  box-shadow: 0 0 0 3px rgba(52, 211, 153, 0.28);
}

.dataspeak-header-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.dataspeak-icon-btn {
  background: transparent;
  border: none;
  color: #ffffff;
  cursor: pointer;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0.9;
  transition: opacity 0.15s, background-color 0.15s;
}

.dataspeak-icon-btn:hover {
  opacity: 1;
  background-color: rgba(255, 255, 255, 0.18);
}

.dataspeak-icon-btn:focus-visible {
  outline: 2px solid rgba(255, 255, 255, 0.85);
  outline-offset: 1px;
}

.dataspeak-messages {
  flex: 1;
  overflow-y: auto;
  padding: 18px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  background-color: #f6f7f9;
  background-image: linear-gradient(180deg, ${a(7)} 0%, rgba(246, 247, 249, 0) 140px);
  scrollbar-width: thin;
  scrollbar-color: rgba(15, 23, 42, 0.18) transparent;
}

.dataspeak-msg-row {
  display: flex;
  flex-direction: column;
  max-width: 86%;
  animation: dataspeak-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both;
}

@keyframes dataspeak-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}

.dataspeak-msg-row.user {
  align-self: flex-end;
  align-items: flex-end;
}

.dataspeak-msg-row.assistant {
  align-self: flex-start;
  align-items: flex-start;
}

.dataspeak-bubble {
  padding: 11px 14px;
  font-size: 14px;
  line-height: 1.55;
  word-break: break-word;
}

.dataspeak-msg-row.user .dataspeak-bubble {
  background-color: ${e};
  background-image: linear-gradient(135deg, ${o} 0%, ${e} 55%, ${s} 100%);
  color: #ffffff;
  border-radius: 18px 18px 6px 18px;
  box-shadow: 0 6px 16px ${a(26)};
}

.dataspeak-msg-row.assistant .dataspeak-bubble {
  background-color: #ffffff;
  color: #1f2937;
  border: 1px solid #e8eaf0;
  border-radius: 18px 18px 18px 6px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 6px 16px rgba(15, 23, 42, 0.05);
}

.dataspeak-sources {
  margin-top: 7px;
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.dataspeak-source-badge {
  font-size: 11px;
  background: #eef2ff;
  background: color-mix(in srgb, ${e} 9%, #ffffff);
  color: #3730a3;
  color: color-mix(in srgb, ${e} 70%, #0f172a);
  border: 1px solid ${a(22)};
  padding: 3px 9px;
  border-radius: 999px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.dataspeak-source-badge.unverified {
  background: #fffbeb;
  color: #b45309;
  border: 1px solid #fde68a;
}

.dataspeak-typing {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 13px 16px;
  background: #ffffff;
  border: 1px solid #e8eaf0;
  border-radius: 18px 18px 18px 6px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 6px 16px rgba(15, 23, 42, 0.05);
  width: fit-content;
}

.dataspeak-dot {
  width: 7px;
  height: 7px;
  border-radius: 4px;
  background-color: ${e};
  opacity: 0.55;
  animation: dataspeak-bounce 1.4s infinite ease-in-out both;
}

.dataspeak-dot:nth-child(1) { animation-delay: -0.32s; }
.dataspeak-dot:nth-child(2) { animation-delay: -0.16s; }

@keyframes dataspeak-bounce {
  0%, 80%, 100% { transform: scale(0.5); opacity: 0.35; }
  40% { transform: scale(1); opacity: 0.9; }
}

.dataspeak-error-banner {
  margin: 8px 16px;
  padding: 8px 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  border-radius: 10px;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.dataspeak-footer {
  padding: 12px 14px 10px;
  background: #ffffff;
  border-top: 1px solid #eef0f4;
  flex-shrink: 0;
}

.dataspeak-input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.dataspeak-input {
  flex: 1;
  border: 1px solid #e3e6ee;
  border-radius: 14px;
  padding: 10px 14px;
  font-size: 14px;
  line-height: 1.4;
  outline: none;
  resize: none;
  max-height: 104px;
  min-height: 42px;
  color: #111827;
  background: #f8f9fb;
  font-family: inherit;
  transition: border-color 0.15s, background-color 0.15s, box-shadow 0.15s;
}

.dataspeak-input::placeholder {
  color: #9aa1b1;
}

.dataspeak-input:focus {
  border-color: ${e};
  background: #ffffff;
  box-shadow: 0 0 0 3px ${a(16)};
}

.dataspeak-send-btn {
  width: 42px;
  height: 42px;
  border-radius: 14px;
  background-color: ${e};
  background-image: linear-gradient(140deg, ${o} 0%, ${e} 50%, ${s} 100%);
  color: #ffffff;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 6px 14px ${a(30)};
  transition: opacity 0.15s, transform 0.15s, box-shadow 0.15s;
}

.dataspeak-send-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
  transform: none;
  box-shadow: none;
}

.dataspeak-send-btn:not(:disabled):hover {
  transform: translateY(-1px);
  box-shadow: 0 8px 18px ${a(38)};
}

.dataspeak-send-btn:focus-visible,
.dataspeak-stop-btn:focus-visible {
  outline: 3px solid ${a(40)};
  outline-offset: 2px;
}

.dataspeak-stop-btn {
  width: 42px;
  height: 42px;
  border-radius: 14px;
  background-color: #ef4444;
  color: #ffffff;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 6px 14px rgba(239, 68, 68, 0.3);
  transition: background-color 0.15s, transform 0.15s;
}

.dataspeak-stop-btn:hover {
  background-color: #dc2626;
  transform: translateY(-1px);
}

.dataspeak-branding {
  text-align: center;
  font-size: 10.5px;
  letter-spacing: 0.02em;
  color: #a0a6b4;
  margin-top: 8px;
}

.dataspeak-branding a {
  color: #6b7280;
  text-decoration: none;
  font-weight: 600;
}

/* Markdown styling inside assistant bubble */
.dataspeak-bubble p {
  margin-bottom: 6px;
}
.dataspeak-bubble p:last-child {
  margin-bottom: 0;
}
.dataspeak-bubble strong {
  font-weight: 600;
}
.dataspeak-bubble em {
  font-style: italic;
}
.dataspeak-bubble code {
  background: #f1f3f7;
  padding: 2px 4px;
  border-radius: 3px;
  font-family: monospace;
  font-size: 12px;
}
.dataspeak-bubble a {
  color: ${e};
  text-decoration: underline;
  word-break: break-all;
}
.dataspeak-bubble ul, .dataspeak-bubble ol {
  margin-left: 18px;
  margin-bottom: 6px;
}

.dataspeak-error-banner {
  background-color: #fee2e2;
  color: #991b1b;
  font-size: 12px;
  padding: 6px 12px;
  border-top: 1px solid #fecaca;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.dataspeak-countdown {
  font-weight: 600;
}

.dataspeak-retry-btn {
  background: #ffffff;
  border: 1px solid #f87171;
  color: #b91c1c;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.15s;
}

.dataspeak-retry-btn:hover {
  background: #fef2f2;
}
`}function fe(e=`#3b82f6`,t=`bottom-right`){let n=document.createElement(`div`);n.id=`dataspeak-chatbot-widget-root`,n.style.setProperty(`display`,`block`,`important`),n.style.setProperty(`visibility`,`visible`,`important`),n.style.setProperty(`position`,`fixed`,`important`),n.style.setProperty(`z-index`,`2147483647`,`important`),n.style.setProperty(`border`,`none`,`important`),n.style.setProperty(`margin`,`0`,`important`),n.style.setProperty(`padding`,`0`,`important`),n.style.setProperty(`width`,`0`,`important`),n.style.setProperty(`height`,`0`,`important`),n.style.setProperty(`overflow`,`visible`,`important`);let r=n.attachShadow({mode:`open`}),i;if(`adoptedStyleSheets`in r&&typeof CSSStyleSheet<`u`&&`replaceSync`in CSSStyleSheet.prototype){let n=new CSSStyleSheet;n.replaceSync(de(e,t)),r.adoptedStyleSheets=[n],i=(e,t)=>{n.replaceSync(de(e,t))}}else{let n=document.createElement(`style`);n.textContent=de(e,t),r.appendChild(n),i=(e,t)=>{n.textContent=de(e,t)}}let a=document.createElement(`div`);return a.id=`dataspeak-widget-app`,r.appendChild(a),document.body.appendChild(n),{host:n,shadowRoot:r,mountContainer:a,updateStyles:i}}var pe,q,me,he=Object.is,ge=0,_e=[],ve=[],J=t,ye=J.__r,be=J.diffed,xe=J.__c,Se=J.unmount;function Ce(e){var t=pe++;J.__h&&J.__h(q,t,ge||e),ge=0;var n=q.__H||(q.__H={__:[],__h:[]});return n.__[t]||(n.__[t]={})}function Y(e){return ge=1,we(Ne,e)}function we(e,t,n){var r,i=Ce(2);return i.t=e,i.__c||(i.__=[n?n(t):Ne(void 0,t),function(e){var t=(i.__N||i.__)[0],n=i.t(t,e);he(t,n)||(i.__N=[n,i.__[1]],i.__c.setState({}))}],i.__c=q,q.__f||(q.__f=!0,q.shouldComponentUpdate=(r=q.shouldComponentUpdate,function(e,t,n){var i=this.__H;if(!i)return!0;var a=!1,o=this.props!=e;if(i.__.some(function(e){e.__N&&(a=!0,he(e.__[0],e.__N[0])||(o=!0))}),r){var s=r.call(this,e,t,n);return a?s||o:s}return!a||o}))),i.__}function X(e,t){var n=Ce(3);!J.__s&&Me(n.__H,t)&&(n.__P=!0,n.__=e,n.u=t,q.__H.__h.push(n))}function Z(e){return ge=5,Te(function(){return{current:e}},[])}function Te(e,t){var n=Ce(7);return Me(n.__H,t)&&(n.__=e(),n.__H=t),n.__}function Ee(e){for(var t,n=[],r=function(){try{Q(t)}catch(r){e?J.__e(r,{__:(t=t.__P)&&t.__v}):(t.__c=function(){throw r},n.push(t))}};t=ve.shift();)r();ve=n}function De(){var e;do for(Ee(1);e=_e.shift();){var t=e.__H;if(e.__P&&t)try{t.__h.some(Q),t.__h.some(je),t.__h=[]}catch(n){t.__h=[],J.__e(n,e.__v)}}while(ve.length)}J.__k=Ee,J.__r=function(e){ye&&ye(e);var t=e.__c,n=t.__H;n&&(q==t?t.__h=[]:(n.__h.some(Q),n.__h.some(je)),n.__h=[],n.__.some(function(e){e.__N&&(e.__=e.__N),e.u=e.__N=void 0})),q=t,pe=0},J.diffed=function(e){be&&be(e);var t=e.__c;t&&t.__H&&(t.__H.__h.length&&Ae(_e.push(t)),t.__H.__.some(function(e){e.u&&(e.__H=e.u)})),q=null},J.__c=function(e,t){t.some(function(e){try{e.__h.some(Q),e.__h=e.__h.filter(function(e){return!e.__||je(e)})}catch(t){e.__h=[function(){throw t}]}}),xe&&xe(e,t)},J.unmount=function(e){Se&&Se(e);var t,n,r=e.__c;r&&r.__H&&(r.__H.__.some(function(r){try{if(r.__P&&r.__c){if(n===void 0){for(n=e.__;n&&(!n.__c||!n.__c.__P);)n=n.__;n&&=n.__c}r.__P=n,Ae(ve.push(r))}else Q(r)}catch(e){t=e}}),r.__H=void 0,t&&J.__e(t,r.__v))};var Oe=typeof requestAnimationFrame==`function`;function ke(e){var t=function(){clearTimeout(n),Oe&&cancelAnimationFrame(r),setTimeout(e)},n=setTimeout(t,35),r=Oe&&requestAnimationFrame(t)}function Ae(e){e!=1&&me==J.requestAnimationFrame||((me=J.requestAnimationFrame)||ke)(De)}function Q(e){var t=e.__c;typeof t==`function`&&(e.__c=void 0,t())}function je(e){e.__c=e.__()}function Me(e,t){return!e||e.length!=t.length||t.some(function(t,n){return!he(t,e[n])})}function Ne(e,t){return typeof t==`function`?t(e):t}function Pe(e){try{let t=new URL(e,`https://dummy-base-domain.internal`);return t.protocol===`http:`||t.protocol===`https:`}catch{return!1}}function Fe(e){let t=[],n=e,r=0;for(;n.length>0;){let e=n.match(/^\[([^\]]+)\]\(([^)]+)\)/);if(e){let i=e[1],a=e[2].trim();Pe(a)?t.push(y(`a`,{key:`lnk-${r++}`,href:a,target:`_blank`,rel:`noopener noreferrer`},i)):t.push(i),n=n.slice(e[0].length);continue}let i=n.match(/^(\*\*|__)(.*?)\1/);if(i&&i[2]){t.push(y(`strong`,{key:`b-${r++}`},Fe(i[2]))),n=n.slice(i[0].length);continue}let a=n.match(/^`([^`]+)`/);if(a&&a[1]){t.push(y(`code`,{key:`code-${r++}`},a[1])),n=n.slice(a[0].length);continue}let o=n.match(/^(\*|_)(.*?)\1/);if(o&&o[2]){t.push(y(`em`,{key:`em-${r++}`},Fe(o[2]))),n=n.slice(o[0].length);continue}let s=n.match(/^\[Source:\s*([^\]]+)\]/);if(s&&s[1]){t.push(y(`span`,{key:`cit-${r++}`,class:`dataspeak-source-badge`},`📄 ${s[1]}`)),n=n.slice(s[0].length);continue}let c=n.search(/(\[|\*\*|__|`|\*|_)/);if(c===-1){t.push(n);break}c===0?(t.push(n[0]),n=n.slice(1)):(t.push(n.slice(0,c)),n=n.slice(c))}return t}function Ie({content:e}){if(!e)return y(`span`,null,``);let t=e.split(`
`),n=[],r=[],i=0;for(let e=0;e<t.length;e++){let a=t[e],o=a.trim(),s=o.match(/^[-*]\s+(.*)$/);s?r.push(y(`li`,{key:`li-${i}-${r.length}`},Fe(s[1]))):(r.length>0&&(n.push(y(`ul`,{key:`ul-${i++}`},r)),r=[]),o.length!==0&&n.push(y(`p`,{key:`p-${i++}`},Fe(a))))}return r.length>0&&n.push(y(`ul`,{key:`ul-${i++}`},r)),y(`div`,{class:`dataspeak-markdown-body`},n)}function Le(e,t,n=24e3){if(t<=0||n<=0)return new ArrayBuffer(0);let r=t/n,i=Math.max(1,Math.floor(e.length/r)),a=new ArrayBuffer(i*2),o=new DataView(a);for(let t=0;t<i;t++){let n=Math.floor(t*r),i=Math.min(e.length,Math.floor((t+1)*r)),a=0,s=0;for(let t=n;t<i;t++)a+=e[t],s++;let c=s>0?a/s:e[n]||0,l=Math.max(-1,Math.min(1,c));o.setInt16(t*2,l<0?l*32768:l*32767,!0)}return a}function Re(e){if(!e.length)return 0;let t=0;for(let n=0;n<e.length;n++)t+=e[n]*e[n];return Math.sqrt(t/e.length)}function ze(e){let{status:t,isMuted:n,isAgentSpeaking:r,agentState:i}=e;return t===`connecting`?`Connecting...`:t===`mic_error`?`Microphone blocked`:t===`error`?`Connection error`:t===`ended`?`Call ended`:t===`escalated`?`Human support`:r?`Speaking`:i===`searching`?`Searching...`:i===`thinking`?`Thinking...`:n?`Muted`:`Listening`}var Be=`
class DataSpeakPcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buf = new Float32Array(1024);
    this._idx = 0;
  }
  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (!input) return true;
    for (let i = 0; i < input.length; i++) {
      this._buf[this._idx++] = input[i];
      if (this._idx >= this._buf.length) {
        this.port.postMessage(this._buf.slice(0));
        this._idx = 0;
      }
    }
    return true;
  }
}
registerProcessor('dataspeak-pcm-capture', DataSpeakPcmProcessor);
`;function Ve({apiBase:e,sessionToken:t,initialEscalationId:n=null,onEscalationChange:r,onClose:i}){let[a,o]=Y(n?`escalated`:`connecting`),[s,c]=Y(`idle`),[l,u]=Y(!1),[d,f]=Y(0),[p,m]=Y([]),[h,g]=Y(``),[_,v]=Y(0),[b,x]=Y(!1),[S,C]=Y(null),[w,T]=Y(n),[E,D]=Y([]),[O,k]=Y(``),[A,j]=Y(0),M=Z(null),N=Z(null),P=Z(null),F=Z(null),I=Z(null),L=Z(0),R=Z([]),z=Z(0),B=Z(!1),V=Z(24e3),H=Z(a),U=Z(!1);X(()=>{B.current=l},[l]),X(()=>{H.current=a},[a]),X(()=>{if(a!==`connected`)return;let e=setInterval(()=>{v(e=>e+1)},1e3);return()=>clearInterval(e)},[a]);let W=()=>{for(let e of R.current)try{e.stop()}catch{}R.current=[],x(!1),N.current&&(L.current=N.current.currentTime)},ee=e=>{let t=N.current;if(!t||e.byteLength<2)return;let n=new DataView(e),r=Math.floor(e.byteLength/2),i=V.current||24e3,a=t.createBuffer(1,r,i),o=a.getChannelData(0);for(let e=0;e<r;e++)o[e]=n.getInt16(e*2,!0)/32768;let s=t.createBufferSource();s.buffer=a,s.connect(t.destination);let l=R.current.length===0?.025:0,u=Math.max(t.currentTime+l,L.current);s.start(u),L.current=u+a.duration,R.current.push(s),x(!0),c(`idle`),s.onended=()=>{R.current=R.current.filter(e=>e!==s),R.current.length===0&&x(!1)}},G=()=>{if(W(),F.current){try{F.current.port.onmessage=null,F.current.disconnect()}catch{}F.current=null}I.current&&=(I.current.disconnect(),null),P.current&&=(P.current.getTracks().forEach(e=>e.stop()),null),N.current&&=(N.current.close().catch(()=>{}),null),f(0)};X(()=>{if(n)return;let i=!1;U.current=!1,o(`connecting`),c(`idle`),C(null),v(0),g(``);let a=e.replace(/\/$/,``).replace(/^https:\/\//i,`wss://`).replace(/^http:\/\//i,`ws://`),s=new WebSocket(`${a}/api/voice/web/ws?token=${encodeURIComponent(t)}`);s.binaryType=`arraybuffer`,M.current=s;let l=(e,t)=>{if(i||B.current||s.readyState!==WebSocket.OPEN){f(0);return}let n=Re(e);f(Math.min(1,n*6)),R.current.length>0&&n>=.08?(z.current+=1,z.current>=2&&(z.current=0,W(),s.send(JSON.stringify({type:`barge_in`})))):z.current=0;let r=Le(e,t,V.current||24e3);s.send(r)};return(async()=>{try{if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia)throw Error(`Microphone API unavailable`);let e=new(window.AudioContext||window.webkitAudioContext);if(e.state===`suspended`&&await e.resume(),i){e.close().catch(()=>{});return}N.current=e;let t=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:!0,noiseSuppression:!0,autoGainControl:!0}});if(i){t.getTracks().forEach(e=>e.stop());return}P.current=t;let n=e.createMediaStreamSource(He(t)),r=!1;if(e.audioWorklet&&typeof Blob<`u`&&typeof URL<`u`)try{let t=new Blob([Be],{type:`application/javascript`}),a=URL.createObjectURL(t);try{await e.audioWorklet.addModule(a)}finally{URL.revokeObjectURL(a)}if(!i){let t=new AudioWorkletNode(e,`dataspeak-pcm-capture`);t.port.onmessage=t=>{t.data instanceof Float32Array&&l(t.data,e.sampleRate)},n.connect(t),t.connect(e.destination),F.current=t,r=!0}}catch{r=!1}if(!r&&!i){let t=e.createScriptProcessor(2048,1,1);I.current=t,t.onaudioprocess=t=>{l(t.inputBuffer.getChannelData(0),e.sampleRate)},n.connect(t),t.connect(e.destination)}}catch{if(i)return;o(`mic_error`),C(`Microphone permission denied or unavailable.`),G();try{(s.readyState===WebSocket.OPEN||s.readyState===WebSocket.CONNECTING)&&s.close(1e3,`Microphone unavailable`)}catch{}}})(),s.onopen=()=>{i||H.current},s.onmessage=e=>{if(!i){if(typeof e.data==`string`)try{let t=JSON.parse(e.data);if(t.type===`session_status`)t.status===`connecting`&&H.current!==`mic_error`&&o(`connecting`);else if(t.type===`session_ready`)t.sample_rate&&(V.current=Number(t.sample_rate)||24e3),H.current!==`mic_error`&&o(`connected`);else if(t.type===`agent_state`)(t.state===`searching`||t.state===`thinking`||t.state===`idle`)&&c(t.state);else if(t.type===`clear_audio`)W(),g(``);else if(t.type===`transcript_delta`&&t.text&&t.role!==`user`)c(`idle`),g(e=>e+String(t.text));else if(t.type===`transcript_final`&&t.text)(t.role||`assistant`)!==`user`&&(g(``),c(`idle`)),m(e=>[...e.slice(-12),{id:`c-${Date.now()}-${Math.random()}`,role:t.role||`assistant`,text:t.text}]);else if(t.type===`turn_complete`)g(``),c(`idle`);else if(t.type===`escalation_started`&&t.escalation_id){let e=Number(t.escalation_id);T(e),r?.(e),o(`escalated`),g(``),c(`idle`),G()}else t.type===`error`&&(C(t.message||`Voice service error`),c(`idle`),t.code===`provider_unavailable`&&o(`error`))}catch{}else e.data instanceof ArrayBuffer&&ee(e.data)}},s.onerror=()=>{!i&&H.current!==`mic_error`&&(o(`error`),C(`Unable to connect to voice support.`))},s.onclose=e=>{G(),i||H.current!==`mic_error`&&H.current!==`escalated`&&(!U.current&&(e.reason||e.code&&e.code!==1e3&&e.code!==1005)&&C(t=>t||e.reason||`Call disconnected (code ${e.code}).`),o(e=>e===`escalated`||e===`mic_error`?e:`ended`))},()=>{i=!0;try{s.readyState===WebSocket.OPEN&&s.send(JSON.stringify({type:`stop`})),s.close()}catch{}G()}},[e,t,n,A]),X(()=>{if(!w)return;let n=!0,r=e.replace(/\/$/,``),i=async()=>{try{let e=await fetch(`${r}/api/voice/widget/escalations/${w}/messages`,{headers:{Authorization:`Bearer ${t}`}});if(e.ok&&n){let t=await e.json();D(t)}}catch{}};i();let a=setInterval(i,2e3);return()=>{n=!1,clearInterval(a)}},[e,t,w]);let te=()=>{U.current=!0,M.current&&M.current.readyState===WebSocket.OPEN&&(M.current.send(JSON.stringify({type:`stop`})),M.current.close()),G(),w&&r?.(null),i()},ne=()=>{m([]),j(e=>e+1)},re=async()=>{let n=O.trim();if(!n||!w)return;k(``);let r=e.replace(/\/$/,``),i=await fetch(`${r}/api/voice/widget/escalations/${w}/messages`,{method:`POST`,headers:{"Content-Type":`application/json`,Authorization:`Bearer ${t}`},body:JSON.stringify({content:n})});if(i.ok){let e=await i.json();D(t=>[...t,e])}},ie=`${String(Math.floor(_/60)).padStart(2,`0`)}:${String(_%60).padStart(2,`0`)}`,K=ze({status:a,isMuted:l,isAgentSpeaking:b,agentState:s}),ae=a===`mic_error`||a===`error`?`rgba(239,68,68,0.2)`:b?`rgba(59,130,246,0.2)`:s===`idle`?l?`rgba(245,158,11,0.18)`:a===`connected`?`rgba(16,185,129,0.18)`:`rgba(148,163,184,0.16)`:`rgba(139,92,246,0.22)`,oe=a===`mic_error`||a===`error`?`#fca5a5`:b?`#93c5fd`:s===`idle`?l?`#fcd34d`:a===`connected`?`#6ee7b7`:`#cbd5e1`:`#c4b5fd`;return y(`div`,{class:`dataspeak-voice-modal`,style:`position:absolute;inset:0;z-index:20;background:#0f172a;color:#f8fafc;display:flex;flex-direction:column;padding:16px;border-radius:inherit;`},[y(`div`,{style:`display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;`},[y(`div`,{style:`font-weight:600;font-size:14px;`},a===`escalated`?`Human Support Takeover`:`AI Voice Support`),y(`button`,{onClick:te,style:`background:#ef4444;color:#fff;border:none;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;`,"aria-label":`Hang up call`},w?`End Chat`:a===`mic_error`||a===`ended`||a===`error`?`Close`:`Hang Up`)]),S&&y(`div`,{style:`background:rgba(239,68,68,0.2);border:1px solid rgba(239,68,68,0.5);padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:8px;`},S),a===`escalated`?y(`div`,{style:`flex:1;display:flex;flex-direction:column;gap:8px;overflow:hidden;`},[y(`div`,{style:`background:rgba(16,185,129,0.2);border:1px solid rgba(16,185,129,0.4);padding:8px;border-radius:6px;font-size:12px;`},`Connected to human support inbox. Replies appear automatically.`),y(`div`,{style:`flex:1;overflow-y:auto;display:flex;flex-direction:column;gap:6px;`},E.map(e=>y(`div`,{key:e.id,style:`padding:8px;border-radius:8px;font-size:12px;background:${e.sender_role===`visitor`?`rgba(59,130,246,0.25)`:`rgba(255,255,255,0.1)`};`},`${e.sender_role===`visitor`?`You`:e.sender_role===`agent`?`Support`:`System`}: ${e.content_masked}`))),y(`div`,{style:`display:flex;gap:6px;`},[y(`input`,{type:`text`,value:O,onInput:e=>k(e.target.value),placeholder:`Message support...`,style:`flex:1;padding:6px 8px;border-radius:6px;border:1px solid #334155;background:#0f172a;color:#fff;font-size:12px;`}),y(`button`,{onClick:re,style:`background:#3b82f6;color:#fff;border:none;border-radius:6px;padding:6px 12px;font-size:12px;cursor:pointer;`},`Send`)])]):y(`div`,{style:`flex:1;display:flex;flex-direction:column;gap:8px;overflow-y:auto;`},[y(`div`,{style:`display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#94a3b8;padding-bottom:6px;border-bottom:1px solid rgba(148,163,184,0.16);`},[y(`div`,{style:`display:flex;align-items:center;gap:8px;`},[y(`span`,{"data-testid":`voice-activity-badge`,style:`display:inline-flex;align-items:center;gap:6px;padding:2px 8px;border-radius:9999px;font-size:11px;font-weight:500;background:${ae};color:${oe};`},K),a===`connected`&&!l&&y(`div`,{title:`Microphone level`,style:`width:36px;height:6px;background:rgba(148,163,184,0.2);border-radius:9999px;overflow:hidden;`},[y(`div`,{style:`height:100%;width:${Math.round(d*100)}%;background:#34d399;transition:width 60ms linear;`})])]),y(`span`,{style:`font-variant-numeric:tabular-nums;`},ie)]),a===`connecting`&&p.length===0&&y(`div`,{style:`font-size:12px;color:#94a3b8;padding:12px 4px;`},`Connecting to voice agent...`),...p.map(e=>y(`div`,{key:e.id,style:`padding:8px 10px;border-radius:8px;font-size:12px;background:${e.role===`user`?`rgba(59,130,246,0.25)`:`rgba(255,255,255,0.08)`};`},`${e.role===`user`?`You: `:`Agent: `}${e.text}`)),h&&y(`div`,{key:`streaming-agent`,style:`padding:8px 10px;border-radius:8px;font-size:12px;background:rgba(255,255,255,0.12);border:1px solid rgba(148,163,184,0.25);`},`Agent: ${h}`)]),a!==`escalated`&&y(`div`,{style:`display:flex;justify-content:center;gap:10px;margin-top:12px;flex-wrap:wrap;`},[(a===`connecting`||a===`connected`)&&y(`button`,{onClick:()=>u(e=>!e),style:`background:#334155;color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;`},l?`Unmute Mic`:`Mute Mic`),(a===`mic_error`||a===`ended`||a===`error`)&&y(`button`,{onClick:ne,style:`background:#2563eb;color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;`},a===`mic_error`?`Retry Microphone`:`Retry Call`),(a===`mic_error`||a===`ended`||a===`error`)&&y(`button`,{onClick:te,style:`background:#334155;color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;`},`Switch to Text Chat`)])])}function He(e){return e}function Ue(e){let t=new Set,n=[];for(let r of e||[]){if(!r)continue;let e=`${(r.document_name||``).trim().toLowerCase()}::${r.page_number??``}`;t.has(e)||(t.add(e),n.push(r))}return n}function We({initialConfig:e}){let[t,n]=Y(!1),[r,i]=Y(e),[a,o]=Y(null),[s,c]=Y([]),[l,u]=Y(``),[d,f]=Y(!1),[p,m]=Y(null),[h,g]=Y(null),[_,v]=Y(null),[b,x]=Y(!1),[S,C]=Y(null),[w,T]=Y(!1),[E,D]=Y(()=>{try{let t=sessionStorage.getItem(`ds_voice_esc_${e.publicKey}`);return t?Number(t):null}catch{return null}}),O=Z(null),k=Z(null),A=Z(null),j=Z(null);X(()=>()=>{j.current?.abort()},[]),X(()=>{let e=te(r.publicKey);e&&o(e);let t=r.greetingMessage||`Hello! How can I help you today?`;c([{id:`msg-greeting`,role:`assistant`,text:t}])},[r.publicKey]),X(()=>{i(e),c(t=>t.length===1&&t[0].id===`msg-greeting`?[{...t[0],text:e.greetingMessage||`Hello! How can I help you today?`}]:t)},[e]),X(()=>{let e=setInterval(async()=>{if(a&&ie(a))try{let e=await ae(r.apiBase,r.publicKey,a);o(e)}catch{}},3e5);return()=>clearInterval(e)},[r.apiBase,r.publicKey,a]),X(()=>{let e=O.current?.parentElement;e&&(typeof e.scrollTo==`function`?e.scrollTo({top:e.scrollHeight,behavior:`smooth`}):e.scrollTop=e.scrollHeight)},[s,d]);let M=e=>{D(e);try{let t=`ds_voice_esc_${r.publicKey}`;e?sessionStorage.setItem(t,String(e)):sessionStorage.removeItem(t)}catch{}},N=Z(null),P=Z(a);P.current=a,X(()=>{let e=`${r.apiBase}|${r.publicKey}`;if(N.current===e&&(!t||P.current!==null))return;N.current=e;let n=!0;return(async()=>{try{let e=await ae(r.apiBase,r.publicKey,P.current);if(!n)return;o(e);let t=await fetch(`${r.apiBase.replace(/\/$/,``)}/api/voice/widget/config`,{headers:{Authorization:`Bearer ${e.sessionToken}`}});if(t.ok&&n){let e=await t.json();x(!!(e.voice_enabled&&e.web_voice_enabled)),C(e.greeting_text||null)}}catch{}})(),()=>{n=!1}},[t,r.apiBase,r.publicKey]);let F=Z(!1);X(()=>{if(t)setTimeout(()=>k.current?.focus(),150);else if(F.current){let e=A.current?.getRootNode();document.hasFocus()&&e&&`activeElement`in e&&e.activeElement&&A.current?.focus()}F.current=t},[t]),X(()=>{let e=e=>{e.key===`Escape`&&t&&n(!1)};return window.addEventListener(`keydown`,e),()=>window.removeEventListener(`keydown`,e)},[t]),X(()=>{if(h===null||h<=0)return;let e=setTimeout(()=>{g(e=>e&&e>1?e-1:null)},1e3);return()=>clearTimeout(e)},[h]);let I=()=>{n(!t),m(null)},L=()=>{j.current&&=(j.current.abort(),null),f(!1),c(e=>e.map((t,n)=>n===e.length-1&&t.role===`assistant`?{...t,isStreaming:!1,text:t.text?t.text+`

*(Generation stopped)*`:`*(Generation cancelled)*`}:t))},R=async()=>{j.current&&=(j.current.abort(),null),f(!1),re(r.publicKey),o(null),c([{id:`msg-greeting-${Date.now()}`,role:`assistant`,text:r.greetingMessage||`Hello! How can I help you today?`}]),m(null)},z=async()=>{let e=l.trim();if(!e||d||h!==null)return;u(``),m(null),v(e);let t=`user-${Date.now()}`,n=`asst-${Date.now()}`;c(r=>[...r,{id:t,role:`user`,text:e},{id:n,role:`assistant`,text:``,isStreaming:!0}]),f(!0);let i=new AbortController;j.current=i;try{let t=await ae(r.apiBase,r.publicKey,a);o(t),await ue(r.apiBase,t.sessionToken,e,t.conversationId,e=>{c(t=>t.map(t=>t.id===n?{...t,text:t.text+e}:t))},e=>{j.current=null,f(!1),v(null),c(t=>t.map(t=>t.id===n?{...t,text:typeof e.replacedAnswer==`string`?e.replacedAnswer:t.text,isStreaming:!1,sources:e.sources}:t))},(e,t)=>{j.current=null,f(!1),m(e),t&&g(t),c(e=>e.filter(e=>!(e.id===n&&!e.text)).map(e=>e.id===n?{...e,isStreaming:!1}:e))},i.signal)}catch(e){j.current=null,f(!1),e.name!==`AbortError`&&!i.signal.aborted&&m(e.message||`Unable to establish secure connection`),c(e=>e.filter(e=>!(e.id===n&&!e.text)).map(e=>e.id===n?{...e,isStreaming:!1}:e))}},B=e=>{e.key===`Enter`&&!e.shiftKey&&(e.preventDefault(),z())};return y(`div`,{class:`dataspeak-container`},[y(`button`,{ref:A,class:`dataspeak-launcher`,onClick:I,"aria-label":t?`Close chat assistant`:`Open chat assistant`,"aria-expanded":t},t?y(`svg`,{viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M18 6L6 18M6 6l12 12`})):y(`svg`,{viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},[y(`path`,{d:`M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z`})])),y(`div`,{class:`dataspeak-panel ${t?`open`:``}`,role:`dialog`,"aria-modal":`true`,"aria-label":r.widgetTitle||`AI Assistant`,"aria-hidden":t?`false`:`true`},[w&&a&&y(Ve,{apiBase:r.apiBase,sessionToken:a.sessionToken,greetingText:S,initialEscalationId:E,onEscalationChange:M,onClose:()=>T(!1)}),y(`div`,{class:`dataspeak-header`},[y(`div`,{class:`dataspeak-header-left`},[y(`div`,{class:`dataspeak-avatar`},`AI`),y(`div`,null,[y(`div`,{class:`dataspeak-header-title`},r.widgetTitle||`AI Assistant`),y(`div`,{class:`dataspeak-header-status`},[y(`span`,{class:`dataspeak-status-dot`}),`Online`])])]),y(`div`,{class:`dataspeak-header-actions`},[(b||E)&&y(`button`,{class:`dataspeak-icon-btn`,onClick:()=>T(!0),title:`Call Support`,"aria-label":`Call Support`},y(`svg`,{width:`18`,height:`18`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z`}))),y(`button`,{class:`dataspeak-icon-btn`,onClick:R,title:`Start new chat`,"aria-label":`Start new chat`},y(`svg`,{width:`18`,height:`18`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8M21 3v5h-5M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16M3 21v-5h5`}))),y(`button`,{class:`dataspeak-icon-btn`,onClick:()=>n(!1),title:`Close chat`,"aria-label":`Close chat`},y(`svg`,{width:`18`,height:`18`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M18 6L6 18M6 6l12 12`})))])]),y(`div`,{class:`dataspeak-messages`,"aria-live":`polite`},[...s.filter(e=>!(d&&e.role===`assistant`&&!e.text)).map(e=>y(`div`,{key:e.id,class:`dataspeak-msg-row ${e.role}`},[y(`div`,{class:`dataspeak-bubble`},e.role===`assistant`?y(Ie,{content:e.text}):e.text),e.sources&&e.sources.length>0?y(`div`,{class:`dataspeak-sources`},Ue(e.sources).map((e,t)=>y(`span`,{key:`src-${t}`,class:`dataspeak-source-badge ${e.grounding_status===`unverified`?`unverified`:``}`,title:e.grounding_status===`unverified`?`Evidence unverified`:void 0},`${e.grounding_status===`unverified`?`⚠️`:`📄`} ${e.document_name}${e.page_number?` (p. ${e.page_number})`:``}`))):null])),d&&s[s.length-1]?.text===``?y(`div`,{class:`dataspeak-typing`,"aria-label":`Assistant is thinking`},[y(`span`,{class:`dataspeak-dot`}),y(`span`,{class:`dataspeak-dot`}),y(`span`,{class:`dataspeak-dot`})]):null,y(`div`,{ref:O})]),p?y(`div`,{class:`dataspeak-error-banner`},[y(`span`,null,p),h===null?_?y(`button`,{class:`dataspeak-retry-btn`,onClick:()=>{let e=_;m(null),e&&(u(e),setTimeout(()=>{k.current?.focus()},50))},"aria-label":`Retry previous message`},`Retry`):null:y(`span`,{class:`dataspeak-countdown`},` (${h}s)`)]):null,y(`div`,{class:`dataspeak-footer`},[y(`div`,{class:`dataspeak-input-row`},[y(`textarea`,{ref:k,class:`dataspeak-input`,placeholder:h===null?`Type a message...`:`Rate limit active... wait ${h}s`,value:l,disabled:h!==null,rows:1,onInput:e=>u(e.target.value),onKeyDown:B}),d?y(`button`,{class:`dataspeak-stop-btn`,onClick:L,"aria-label":`Stop generation`,title:`Stop generation`},y(`svg`,{width:`14`,height:`14`,viewBox:`0 0 24 24`,fill:`currentColor`},y(`rect`,{x:`4`,y:`4`,width:`16`,height:`16`,rx:`2`}))):y(`button`,{class:`dataspeak-send-btn`,onClick:z,disabled:!l.trim()||h!==null,"aria-label":`Send message`},y(`svg`,{width:`16`,height:`16`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2.5`},y(`path`,{d:`M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z`})))]),y(`div`,{class:`dataspeak-branding`},[`Powered by `,y(`a`,{href:`https://dataspeak.ai`,target:`_blank`,rel:`noopener noreferrer`},`DataSpeakAI`)])])])])}var $=document.currentScript||null;function Ge(){let e={},t=``,n=window.location.origin,r=`#3b82f6`,i=`AI Assistant`,a=`Hello! How can I help you today?`,o=`bottom-right`;if($){t=$.getAttribute(`data-key`)||``;let s=$.src;if(s)try{n=new URL(s).origin}catch{}let c=$.getAttribute(`data-api`);c&&(n=c),$.getAttribute(`data-theme`)&&(r=$.getAttribute(`data-theme`),e.themeColor=r),$.getAttribute(`data-title`)&&(i=$.getAttribute(`data-title`),e.widgetTitle=i),$.getAttribute(`data-position`)&&(o=$.getAttribute(`data-position`),e.position=o),$.getAttribute(`data-welcome`)&&(a=$.getAttribute(`data-welcome`),e.greetingMessage=a)}return{config:{publicKey:t,apiBase:n,themeColor:r,widgetTitle:i,greetingMessage:a,position:o,welcomeDelay:1,soundEnabled:!1},explicit:e}}function Ke(e){let{config:t,explicit:n}=Ge(),r={...t,...e},i={...n,...e};if(!r.publicKey){console.warn(`[DataSpeakAI] Missing data-key on widget script. Widget initialization aborted.`);return}let a=W($?.getAttribute(`data-preview-session`));if(a&&ee(r.publicKey,a),document.getElementById(`dataspeak-chatbot-widget-root`))return;let o=fe(r.themeColor,r.position);return V(y(We,{initialConfig:r}),o.mountContainer),se(r.apiBase,r.publicKey).then(e=>{let t=oe(r,e,i);o.updateStyles(t.themeColor,t.position),V(y(We,{initialConfig:t}),o.mountContainer)}).catch(()=>{}),o}return typeof window<`u`&&(document.readyState===`loading`?document.addEventListener(`DOMContentLoaded`,()=>Ke()):Ke(),window.DataSpeakAI={init:Ke,version:`1.0.0`}),e.initWidget=Ke,e})({});