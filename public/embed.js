var DataSpeakEmbedSDK=(function(e){Object.defineProperty(e,Symbol.toStringTag,{value:`Module`});var t,n,r,i,a,o,s,c,l,u,d=Symbol.for(`pv`),f={},p=[],m=/^m(i|n|o|s|text|space)$/,h=Array.isArray,g=p.slice,_=Object.assign;function v(e){e&&e.parentNode&&e.remove()}function y(e,t,n){var r,i,a,o={},s=arguments.length;for(a in t)a==`key`?r=t[a]:a==`ref`&&typeof e!=`function`?i=t[a]:o[a]=t[a];return s>2&&(o.children=s>3?g.call(arguments,2):n),b(e,o,r,i,null)}function b(e,r,i,a,o){var s={type:e,props:r,key:i,ref:a,__k:null,__:null,__b:0,__e:null,__c:null,constructor:d,__v:o||++n,__i:-1,__u:0};return!o&&t.vnode&&t.vnode(s),s}function x(e){return e.children}function S(e,t){this.props=e,this.context=t,this.__g=0}function C(e,t){if(t!=null){for(var n;t<e.__k.length;t++)if((n=e.__k[t])&&n.__e)return n.__e;if(typeof e.type!=`function`||e.props.__P)return null}return e.__&&C(e.__,e.__i+1)}function w(e){(8&e.__g||(e.__g|=8,r.push(e),a++))&&i==t.debounceRendering||((i=t.debounceRendering)||queueMicrotask)(T)}function T(){try{for(var e,n,s,c,l,u,f,p=1;r.length;)if(t.__k&&t.__k(),r.length>p&&r.sort(o),e=r.shift(),p=r.length,e&&8&e.__g&&(l=e.__P)&&(c=(n=e.__v).__e,u=[],f=[],(s=_({constructor:d},n)).__v=n.__v+1,t.vnode&&t.vnode(s),M(l,s,n,e.__n,l.namespaceURI,32&n.__u?[c]:null,u,c||C(n),32&n.__u,f),s.__v=n.__v,s.__.__k[s.__i]=s,P(u,s,f),n.__=n.__e=null,s.__e!=c))for(;(s=s.__)&&s.__c&&!s.props.__P;)s.__e=null,s.__k.some(function(e){return e&&(s.__e=e.__e)})}finally{(a=r.length)&&(i||queueMicrotask)(T)}}function ee(e,t,n,r,i,a,o,s,c,l,u){var d,m,g,_,v,y,b,x=r.__k||p;for(h(t)||(t=[t]),c=E(n,t,x,c,y=t.length),d=0;d<y;d++)(g=n.__k[d])!=null&&(m=~g.__i&&x[g.__i]||f,g.__i=d,b=M(e,g,m,i,a,o,s,c,l,u),_=g.__e,(m.ref!=g.ref||8&m.__u)&&(m.ref&&F(m.ref,null,g,m),g.ref&&u.push(g.ref,g.__c||_,g)),v||=_,!(4&g.__u)||g.__v&&c&&c==m.__e&&typeof g.type==`function`?typeof g.type==`function`&&b!==void 0?c=b:_&&(c=_.nextSibling):c=D(g,c,e,!m.__v),m.__&&(m.__=m.__e=null),g.__u&=-21);return n.__e=v,c}function E(e,t,n,r,i){var a,o,s,c,l,u,f,p,m,g=n.length,_=g,v=0,y=0,S=e.__k=Array(i);for(a=0;a<i;a++)(o=t[a])!=null&&typeof o!=`boolean`&&typeof o!=`function`?(typeof o!=`object`||o.constructor===String?o=S[a]=b(null,o):h(o)?o=S[a]=b(x,{children:o}):o.constructor===d&&o.__b?o=S[a]=b(o.type,o.props,o.key,o.ref,o.__v):S[a]=o,c=a+v,o.__=e,o.__b=e.__b+1,s=null,~(l=o.__i=O(o,n,c,_))&&(_--,(s=n[l])&&(s.__u|=2)),s&&s.__v?(o.__u|=16,l==c-1?v--:l==c+1?v++:l!=c&&(l>c?v--:v++,y=1)):(~l||(i>g?v--:i<g&&v++),typeof o.type!=`function`&&(o.__u|=4))):S[a]=null;if(y){for(u=[],f=[],a=0;a<i;a++)if((o=S[a])&&16&o.__u){for(v=0,p=u.length;v<p;)u[m=v+p>>1]<o.__i?v=m+1:p=m;u[v]=o.__i,f[a]=v+1}for(v=u.length;a--;)f[a]&&(f[a]==v?v--:S[a].__u|=4)}if(_)for(a=0;a<g;a++)!(s=n[a])||2&s.__u||(s.__e==r&&(r=C(s)),I(s,s));return r}function D(e,t,n,r){var i,a,o,s,c;if(typeof e.type==`function`){if(e.props.__P)return t;if(i=e.__k)for(a=0;a<i.length;a++)(o=i[a])&&(o.__=e,t=D(o,t,n,!1));return t}for(t&&!t.parentNode&&(t=C(e))&&!t.parentNode&&(t=null),s=e.__e,c=t;c&&c.nodeType==8;)c=c.nextSibling;for(s!=c&&(!r&&n.moveBefore&&s.parentNode?n.moveBefore(s,t):n.insertBefore(s,t||null)),t=s;(t&&=t.nextSibling)&&t.nodeType==8&&!t.data.startsWith(`$s`););return t}function O(e,t,n,r){var i,a=e.key,o=e.type,s=t[n],c=s&&!(2&s.__u);if(s===null&&a==null||c&&a==s.key&&o==s.type)return n;if(r>+!!c){for(i=n-1;i>=0;i--)if((s=t[i])&&!(2&s.__u)&&a==s.key&&o==s.type)return i;for(i=n+1;i<t.length;i++)if((s=t[i])&&!(2&s.__u)&&a==s.key&&o==s.type)return i}return-1}function k(e,t,n){n??=``,t[0]==`-`?e.setProperty(t,n):e[t]=n}function A(e,t,n,r,i){var a,o;if(t==`style`){if(typeof n==`string`)e.style.cssText=n;else{if(typeof r==`string`&&(e.style.cssText=r=``),r)for(t in r)n&&t in n||k(e.style,t);if(n)for(t in n)r&&n[t]===r[t]||k(e.style,t,n[t])}}else if(t[0]==`o`&&t[1]==`n`)typeof n!=`function`&&(n=null),(e.__e||={})[t]=n,n&&typeof r==`function`||(o=u[t]||(u[t]=j(t)),(e.__a||={})[t]=l,a=t!=(t=t.replace(c,`$1`)),(t=t.slice(2))[0]<`a`&&(t=t.toLowerCase()),n?e.addEventListener(t,o,a):e.removeEventListener(t,o,a));else{if(i==`http://www.w3.org/2000/svg`)t=t.replace(/xlink(H|:h)/,`h`).replace(/sName$/,`s`);else if(t!=`width`&&t!=`height`&&t!=`href`&&t!=`list`&&t!=`form`&&t!=`tabIndex`&&t!=`download`&&t!=`rowSpan`&&t!=`colSpan`&&t!=`role`&&t!=`popover`&&t in e)try{e[t]=n??``;return}catch{}if(typeof n==`function`)return;n==null||!1===n&&t[4]!=`-`?e.removeAttribute(t):e.setAttribute(t,t==`popover`&&n==1?``:n)}}function j(e){return function(n){var r=this.__e;if(r){if(r=r[e],n[s]==null)n[s]=l++;else if(n[s]<this.__a[e])return;return r(t.event?t.event(n):n)}}}function M(e,n,r,i,a,o,s,c,l,u){var f,m,h,g,y,b,w,T,E,D,O,k,A,j,M,P,F,L,R=n.type;if(n.constructor!==d)return null;128&r.__u&&(l=32&r.__u,f=r.__c.__z)&&(n.__u|=l,m=o=[],f.nodeType==8?c=N(f,o):o.push(f),c=o[0]||c),(f=t.__b)&&f(n);e:if(typeof R==`function`){h=s.length;try{if(T=n.props,E=(f=R.prototype)&&f.render,D=(f=R.contextType)&&i[f.__c],O=f?D?D.props.value:f.__:i,(g=r.__c)?(n.__c=g,2&g.__g&&(g.__g|=1)):(E?n.__c=g=new R(T,O):(n.__c=g=new S(T,O),g.constructor=R,g.render=re),D&&D.sub(g),g.state||(g.state={}),g.__n=i,g.__g|=8,g.__h=[],g.__k=[]),E&&(g.__s||(g.__s=g.state),R.getDerivedStateFromProps&&(g.__s==g.state&&(g.__s=_({},g.__s)),_(g.__s,R.getDerivedStateFromProps(T,g.__s)))),y=g.props,b=g.state,g.__v=n,r.__c){if(T!==y&&E&&!R.getDerivedStateFromProps&&g.componentWillReceiveProps&&g.componentWillReceiveProps(T,O),n.__v==r.__v&&!(8&g.__g)||!(4&g.__g)&&g.shouldComponentUpdate&&!1===g.shouldComponentUpdate(T,g.__s,O)){n.__v!=r.__v&&(g.props=T,g.state=g.__s,g.__g&=-9),n.__e=r.__e,n.__k=r.__k,n.__k.some(function(e){e&&(e.__=n)}),p.push.apply(g.__h,g.__k),g.__k=[],g.__h.length&&s.push(g),c=C(r);break e}g.componentWillUpdate&&g.componentWillUpdate(T,g.__s,O),E&&g.componentDidUpdate&&g.__h.push(function(){g.componentDidUpdate(y,b,w)})}else E&&!R.getDerivedStateFromProps&&g.componentWillMount&&g.componentWillMount(),E&&g.componentDidMount&&g.__h.push(g.componentDidMount);g.context=O,g.props=T,g.__P=e,g.__g&=-5,k=t.__r,A=E?1:25;do g.__g&=-9,k&&k(n),f=g.render(g.props,g.state=g.__s,g.context);while(8&g.__g&&--A);E&&(p.push.apply(g.__h,g.__k),g.__k=[]),g.state=g.__s,g.getChildContext&&(i=_({},i,g.getChildContext())),E&&r.__c&&g.getSnapshotBeforeUpdate&&(w=g.getSnapshotBeforeUpdate(y,b)),j=f&&f.type===x&&f.key==null?f.props.children:f,T.__P&&(f=c,a=(e=T.__P).namespaceURI,l=o=null,r.props&&r.props.__P!=e&&(r.__k.some(function(e){e&&I(e,e)}),r.__k=null),c=r.__k&&C(r,0)),c=ee(e,j,n,r,i,a,o,s,c,l,u),T.__P&&(n.__e=null,c=f),n.__u&=-161,m&&m.some(v),g.__h.length&&s.push(g),1&g.__g&&(g.__g&=-4)}catch(e){if(s.length=h,n.__v=null,l||o){if(e&&e.then){if(n.__u|=128|l,o){for(~(F=o.indexOf(c||void 0))||(F=o.length);(L=o[F-1])&&L.nodeType==8;)F--;for(;F<o.length;F++)if(L=o[F]){if(o[F]=null,M){if(L==P)break}else{if(L.nodeType!=8)break;L.data.startsWith(`$s`)&&(P=N(M=L))}}}if(!M){for(;c&&c.nodeType==8&&c.nextSibling;)c=c.nextSibling;M=c}(f=N(M=n.__c.__z||(n.__c.__z=M)))?(n.__e=M,c=f):n.__e=c,c&&=c.nextSibling}else o&&o.some(v)}else n.__e=r.__e;n.__k||=r.__k||[],n.__k.some(function(e){e&&(e.__=n)}),e&&e.then||te(n),(f=r.__c)&&f.__v!=n&&((n.__c=f).__v=n),t.__e(e,n,r)}}else c=n.__e=ne(r.__e,n,r,i,a,o,s,l,u,e);return(f=t.diffed)&&f(n),c}function N(e,t){if(e&&e.nodeType==8&&e.data.startsWith(`$s`))for(var n=1;e=e.nextSibling;){if(e.nodeType==8){if(e.data.startsWith(`$s`))n++;else if(e.data.startsWith(`/$s`)&&!--n)return e}t&&t.push(e)}}function te(e){e&&(e.__c&&(e.__c.__g|=4),e.__k&&e.__k.some(te))}function P(e,n,r){for(var i=0;i<r.length;)F(r[i++],r[i++],r[i++]);t.__c&&t.__c(n,e),e.some(function(n){try{e=n.__h,n.__h=[],e.some(function(e){e.call(n)})}catch(e){t.__e(e,n.__v)}})}function ne(e,n,r,i,a,o,s,c,l,u){var d,p,h,_,y,b,x,S,w=r.props||f,T=n.props,E=n.type;if(E==`svg`?a=`http://www.w3.org/2000/svg`:E==`math`?a=`http://www.w3.org/1998/Math/MathML`:a||=`http://www.w3.org/1999/xhtml`,o){for(d=0;d<o.length;d++)if((y=o[d])&&(E?y.localName==E:y.nodeType==3)){e=y,o[d]=null;break}}if(!e){if(S=u.ownerDocument||document,!E)return S.createTextNode(T);e=S.createElementNS(a,E,T.is?T:u),c&&=(t.__m&&t.__m(n,o),!1),o=null}if(E){if(u=E==`template`&&e.content||e,o=E==`textarea`&&T.defaultValue!=null?null:o&&g.call(u.childNodes),!c&&o)for(w={},d=0;d<e.attributes.length;d++)w[(y=e.attributes[d]).name]=y.value;for(d in w)y=w[d],d==`dangerouslySetInnerHTML`?h=y:d==`children`||d in T||d==`value`&&`defaultValue`in T||d==`checked`&&`defaultChecked`in T||A(e,d,null,y,a);for(d in T)y=T[d],d==`children`?_=y:d==`dangerouslySetInnerHTML`?p=y:d==`value`?b=y:d==`checked`?x=y:c&&typeof y!=`function`||w[d]===y||A(e,d,y,w[d],a);p?(c||h&&(p.__html==h.__html||p.__html==e.innerHTML)||(e.innerHTML=p.__html),n.__k=[]):(h&&(e.textContent=``),(E==`foreignObject`||a==`http://www.w3.org/1998/Math/MathML`&&m.test(E))&&(a=`http://www.w3.org/1999/xhtml`),ee(u,_,n,r,i,a,o,s,o?o[0]:r.__k&&C(r,0),c,l),o&&o.some(v)),c&&E!=`textarea`||(d=`value`,E==`progress`&&b==null?e.removeAttribute(d):b==null||b===e[d]&&(E!=`progress`||b)||A(e,d,b,w[d],a),d=`checked`,x!=null&&x!=e[d]&&A(e,d,x,w[d],a))}else w===T||c&&e.data==T||(e.data=T);return e}function F(e,n,r,i){try{typeof e==`function`?n?n.__x=e(n)||1:(i&&=i.__c||i.__e)&&(n=i.__x)&&(i.__x=null,typeof n==`function`?n():e(null)):e.current=n}catch(e){t.__e(e,r)}}function I(e,n,r){var i,a,o,s;if(t.unmount&&t.unmount(e),!(i=e.ref)||i.current&&i.current!=e.__e||F(i,null,n,e),i=e.__c){if(i.componentWillUnmount)try{i.componentWillUnmount()}catch(e){t.__e(e,n)}i.__P=i.__n=null}if(i=e.__k)for(s=0;s<i.length;s++)i[s]&&I(i[s],n,typeof e.type!=`function`||r&&!e.props.__P);r||((i=e.__c)&&(i=i.__z)&&(a=N(i,o=[]))&&(i==e.__e&&o.some(v),v(a),v(i)),v(e.__e)),e.__e=e.__c=e.__=null}function re(e,t,n){return this.constructor(e,n)}function L(e,n){var r,i,a,o;t.__&&t.__(e,n),n.nodeType==9&&(n=n.documentElement),i=(r=e&&32&e.__u)?null:n.__k,n.__k=b(x,{children:[e]}),a=[],o=[],M(n,n.__k,i||f,f,n.namespaceURI,i?null:n.firstChild?g.call(n.childNodes):null,a,i?i.__e:n.firstChild,r,o),P(a,n.__k,o),n.__k.props.children=null}t={__e:function(e,t,n,r){for(var i,o,s;t=t.__;)if((i=t.__c)&&(t=i.__v)&&!(1&i.__g)){i.__g|=4;try{if((s=(o=i.constructor)&&o.getDerivedStateFromError)&&i.setState(o.getDerivedStateFromError(e)),i.componentDidCatch&&(i.componentDidCatch(e,r||{}),s=1),s&&8&i.__g)return void(i.__g|=2)}catch(t){e=t}}throw a=0,e}},n=0,S.prototype.setState=function(e,t){var n=this.__s;n&&n!=this.state||(n=this.__s=_({},this.state)),typeof e==`function`&&(e=e(_({},n),this.props)),e&&(_(n,e),this.__v&&(t&&this.__k.push(t),w(this)))},S.prototype.forceUpdate=function(e){this.__v&&(this.__g|=4,e&&this.__h.push(e),w(this))},S.prototype.render=x,r=[],a=0,o=function(e,t){return e.__v.__b-t.__v.__b},s=Symbol(),c=/(PointerCapture)$|Capture$/i,l=0,u={};var R,z,ie,B=Object.is,ae=0,oe=[],V=[],H=t,se=H.__r,ce=H.diffed,le=H.__c,ue=H.unmount;function de(e){var t=R++;H.__h&&H.__h(z,t,ae||e),ae=0;var n=z.__H||(z.__H={__:[],__h:[]});return n.__[t]||(n.__[t]={})}function U(e){return ae=1,et(st,e)}function et(e,t,n){var r,i=de(2);return i.t=e,i.__c||(i.__=[n?n(t):st(void 0,t),function(e){var t=(i.__N||i.__)[0],n=i.t(t,e);B(t,n)||(i.__N=[n,i.__[1]],i.__c.setState({}))}],i.__c=z,z.__f||(z.__f=!0,z.shouldComponentUpdate=(r=z.shouldComponentUpdate,function(e,t,n){var i=this.__H;if(!i)return!0;var a=!1,o=this.props!=e;if(i.__.some(function(e){e.__N&&(a=!0,B(e.__[0],e.__N[0])||(o=!0))}),r){var s=r.call(this,e,t,n);return a?s||o:s}return!a||o}))),i.__}function W(e,t){var n=de(3);!H.__s&&ot(n.__H,t)&&(n.__P=!0,n.__=e,n.u=t,z.__H.__h.push(n))}function tt(e){for(var t,n=[],r=function(){try{G(t)}catch(r){e?H.__e(r,{__:(t=t.__P)&&t.__v}):(t.__c=function(){throw r},n.push(t))}};t=V.shift();)r();V=n}function nt(){var e;do for(tt(1);e=oe.shift();){var t=e.__H;if(e.__P&&t)try{t.__h.some(G),t.__h.some(K),t.__h=[]}catch(n){t.__h=[],H.__e(n,e.__v)}}while(V.length)}H.__k=tt,H.__r=function(e){se&&se(e);var t=e.__c,n=t.__H;n&&(z==t?t.__h=[]:(n.__h.some(G),n.__h.some(K)),n.__h=[],n.__.some(function(e){e.__N&&(e.__=e.__N),e.u=e.__N=void 0})),z=t,R=0},H.diffed=function(e){ce&&ce(e);var t=e.__c;t&&t.__H&&(t.__H.__h.length&&at(oe.push(t)),t.__H.__.some(function(e){e.u&&(e.__H=e.u)})),z=null},H.__c=function(e,t){t.some(function(e){try{e.__h.some(G),e.__h=e.__h.filter(function(e){return!e.__||K(e)})}catch(t){e.__h=[function(){throw t}]}}),le&&le(e,t)},H.unmount=function(e){ue&&ue(e);var t,n,r=e.__c;r&&r.__H&&(r.__H.__.some(function(r){try{if(r.__P&&r.__c){if(n===void 0){for(n=e.__;n&&(!n.__c||!n.__c.__P);)n=n.__;n&&=n.__c}r.__P=n,at(V.push(r))}else G(r)}catch(e){t=e}}),r.__H=void 0,t&&H.__e(t,r.__v))};var rt=typeof requestAnimationFrame==`function`;function it(e){var t=function(){clearTimeout(n),rt&&cancelAnimationFrame(r),setTimeout(e)},n=setTimeout(t,35),r=rt&&requestAnimationFrame(t)}function at(e){e!=1&&ie==H.requestAnimationFrame||((ie=H.requestAnimationFrame)||it)(nt)}function G(e){var t=e.__c;typeof t==`function`&&(e.__c=void 0,t())}function K(e){e.__c=e.__()}function ot(e,t){return!e||e.length!=t.length||t.some(function(t,n){return!B(t,e[n])})}function st(e,t){return typeof t==`function`?t(e):t}function q(e){if(!e||typeof e!=`string`)return null;let t=e.split(`.`);if(t.length!==3||!t[1])return null;try{let e=t[1].replace(/-/g,`+`).replace(/_/g,`/`),n=(4-e.length%4)%4,r=atob(e+`=`.repeat(n)),i=JSON.parse(r);return typeof i?.show_branding==`boolean`?i.show_branding:null}catch{return null}}function ct(e,t){return`${(e||``).trim().replace(/\/+$/,``)}${t}`}async function lt(e,t,n,r=12){let i=await fetch(ct(e,`/api/embed/kpis`),{method:`POST`,headers:{"Content-Type":`application/json`,Authorization:`Bearer ${t}`},body:JSON.stringify({dashboard_id:n??null,limit:r})});if(!i.ok){let e=await i.json().catch(()=>({detail:`HTTP ${i.status}`}));throw Error(e?.detail||`Failed to load KPIs (${i.status})`)}return i.json()}async function ut(e,t,n){let r=await fetch(ct(e,`/api/embed/ask`),{method:`POST`,headers:{"Content-Type":`application/json`,Authorization:`Bearer ${t}`},body:JSON.stringify({question:n})});if(!r.ok){let e=await r.json().catch(()=>({detail:`HTTP ${r.status}`}));throw Error(e?.detail||`Query failed (${r.status})`)}return r.json()}var dt=Symbol.for(`pv`),en=0;function J(e,n,r,i,a,o){n||={};var s,c,l=n;if(`ref`in l&&typeof e!=`function`)for(c in l={},n)c==`ref`?s=n[c]:l[c]=n[c];var u={type:e,props:l,key:r,ref:s,__k:null,__:null,__b:0,__e:null,__c:null,constructor:dt,__v:--en,__i:-1,__u:0};return(a||o)&&(u.__source=a,u.__self=o),t.vnode&&t.vnode(u),u}function tn(e){return e==null?`—`:typeof e==`number`?new Intl.NumberFormat(void 0,{maximumFractionDigits:2}).format(e):String(e)}function nn({apiBase:e,sessionToken:t,dashboardId:n,title:r=`KPI Overview`}){let[i,a]=U([]),[o,s]=U(!1),[c,l]=U(null),[u,d]=U(()=>q(t));return W(()=>{d(q(t))},[t]),W(()=>{if(!e||!t)return;let r=!0;return s(!0),l(null),lt(e,t,n).then(e=>{r&&(a(e.kpis||[]),typeof e.show_branding==`boolean`&&d(e.show_branding))}).catch(e=>{r&&l(e.message)}).finally(()=>{r&&s(!1)}),()=>{r=!1}},[e,t,n]),J(`div`,{className:`ds-root`,children:[J(`div`,{className:`ds-header`,children:[J(`h3`,{className:`ds-title`,children:r}),J(`span`,{className:`ds-badge`,children:`RLS-Scoped`})]}),!t&&J(`div`,{className:`ds-state`,children:`Waiting for verified embed session token.`}),o&&J(`div`,{className:`ds-state`,children:`Loading metrics…`}),c&&J(`div`,{className:`ds-error`,children:c}),!o&&!c&&t&&i.length===0&&J(`div`,{className:`ds-state`,children:`No KPIs available for this scope.`}),!o&&!c&&i.length>0&&J(`div`,{className:`ds-grid`,children:i.map(e=>J(`div`,{className:`ds-card`,children:[J(`p`,{className:`ds-kpi-label`,children:e.label}),J(`p`,{className:`ds-kpi-value`,children:[tn(e.value),e.unit?J(`span`,{className:`ds-kpi-unit`,children:e.unit}):null]})]},e.id))}),u===!0&&J(`div`,{className:`ds-footer`,children:[`Powered by`,` `,J(`a`,{href:`https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by`,target:`_blank`,rel:`noopener noreferrer`,children:`DataSpeakAI`})]})]})}function rn({apiBase:e,sessionToken:t,placeholder:n=`Ask a question about your data…`}){let[r,i]=U(``),[a,o]=U(!1),[s,c]=U(null),[l,u]=U(null),[d,f]=U(()=>q(t));return W(()=>{f(q(t))},[t]),J(`div`,{className:`ds-root`,children:[J(`div`,{className:`ds-header`,children:[J(`h3`,{className:`ds-title`,children:`Ask Your Data`}),J(`span`,{className:`ds-badge`,children:`Read-Only`})]}),J(`form`,{className:`ds-form`,onSubmit:async n=>{n.preventDefault();let i=r.trim();if(i&&e&&t){o(!0),c(null);try{let n=await ut(e,t,i);u(n),typeof n.show_branding==`boolean`&&f(n.show_branding)}catch(e){c(e instanceof Error?e.message:`Query failed`)}finally{o(!1)}}},children:[J(`input`,{className:`ds-input`,type:`text`,value:r,placeholder:n,onInput:e=>i(e.target.value),disabled:a||!t,"aria-label":`Ask a data question`}),J(`button`,{className:`ds-btn`,type:`submit`,disabled:a||!t||!r.trim(),children:a?`Running…`:`Ask`})]}),s&&J(`div`,{className:`ds-error`,children:s}),l&&J(`div`,{className:`ds-answer`,children:[J(`div`,{children:l.answer}),l.columns?.length>0&&l.rows?.length>0&&J(`div`,{className:`ds-table-wrap`,children:J(`table`,{className:`ds-table`,children:[J(`thead`,{children:J(`tr`,{children:l.columns.map(e=>J(`th`,{children:e},e))})}),J(`tbody`,{children:l.rows.slice(0,10).map((e,t)=>J(`tr`,{children:l.columns.map(t=>J(`td`,{children:String(e[t]??``)},t))},t))})]})})]}),d===!0&&J(`div`,{className:`ds-footer`,children:[`Powered by`,` `,J(`a`,{href:`https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by`,target:`_blank`,rel:`noopener noreferrer`,children:`DataSpeakAI`})]})]})}var an=/^\/[A-Za-z0-9._~\-/%*]{0,199}$/,on=[`Inter`,`Roboto`,`Open Sans`,`Lato`,`Montserrat`,`Poppins`,`Nunito`,`Source Sans 3`,`Raleway`,`Work Sans`,`DM Sans`,`Manrope`,`Plus Jakarta Sans`,`Outfit`,`Rubik`,`Merriweather`,`Playfair Display`,`Lora`,`IBM Plex Sans`,`Space Grotesk`],sn=[`system-sans`,`system-serif`,`system-mono`],cn=/^#[0-9a-fA-F]{6}$/,ln=/^[A-Za-z0-9 \-]{1,40}$/,un=/^\/api\/widget\/assets\/[0-9a-f]{32}\.(png|jpg|webp|gif)$/,dn=`#3b82f6`;function er(e=dn){let t=cn.test(e)?e.toLowerCase():dn;return{version:1,preset:null,mode:`light`,colors:{primary:t,header_bg:t,header_text:`#ffffff`,background:`#ffffff`,bot_bubble:`#f3f4f6`,bot_text:`#111827`,user_bubble:t,user_text:`#ffffff`,input_bg:`#ffffff`,border:`#e5e7eb`,launcher_bg:t,launcher_icon:`#ffffff`},typography:{font:`system-sans`,base_size:14,heading_weight:650},shape:{panel_radius:22,bubble_radius:16,panel_width:384,panel_height:600,position:`bottom-right`,offset_x:24,offset_y:24,launcher_shape:`circle`,launcher_size:58,launcher_icon:`chat`,launcher_label:`Chat with us`,header_style:`gradient`,density:`comfortable`,shadow:`soft`,panel_style:`solid`},branding:{logo_url:null,avatar:{kind:`initials`,url:null,initials:`AI`},subtitle:`Online`,input_placeholder:`Ask a question...`,starter_questions:[],show_branding:!0},behavior:tr()}}function tr(){return{teaser:{enabled:!1,delay_seconds:5,text:``,frequency:`session`},sound:!1,mobile_fullscreen:!0,hide_on_mobile:!1,page_rules:{mode:`all`,paths:[]}}}function Y(e){return typeof e==`object`&&!!e&&!Array.isArray(e)}function nr(e,t){return typeof e==`string`&&cn.test(e.trim())?e.trim().toLowerCase():t}function X(e,t,n,r){let i=typeof e==`number`?e:typeof e==`string`?Number(e):NaN;return Number.isFinite(i)?Math.min(n,Math.max(t,Math.round(i))):r}function Z(e,t,n){return typeof e==`string`&&t.includes(e)?e:n}function Q(e,t,n){return typeof e==`string`?e.trim().slice(0,t):n}function rr(e){if(typeof e!=`string`)return null;let t=e.trim();if(!t||t.length>500)return null;if(un.test(t))return t;if(/["'<>\\\s()]/.test(t))return null;try{let e=new URL(t);return e.protocol!==`https:`&&e.protocol!==`http:`||e.username||e.password?null:t}catch{return null}}function ir(e){return typeof e==`string`?sn.includes(e)?!0:e.startsWith(`google:`)?on.includes(e.slice(7)):e.startsWith(`site:`)?ln.test(e.slice(5)):!1:!1}function ar(e,t=dn){let n=er(nr(Y(e)&&Y(e.colors)?e.colors.primary:void 0,t));if(!Y(e))return n;let r=Y(e.colors)?e.colors:{},i=Y(e.typography)?e.typography:{},a=Y(e.shape)?e.shape:{},o=Y(e.branding)?e.branding:{},s=Y(o.avatar)?o.avatar:{},c={...n.colors};for(let e of Object.keys(c))c[e]=nr(r[e],n.colors[e]);let l=Array.isArray(o.starter_questions)?o.starter_questions.filter(e=>typeof e==`string`&&e.trim()!==``).map(e=>e.trim().slice(0,100)).slice(0,4):[];return{version:1,preset:typeof e.preset==`string`?e.preset.slice(0,40):null,mode:Z(e.mode,[`light`,`dark`,`auto`],n.mode),colors:c,typography:{font:ir(i.font)?i.font:n.typography.font,base_size:X(i.base_size,13,17,n.typography.base_size),heading_weight:X(i.heading_weight,500,800,n.typography.heading_weight)},shape:{panel_radius:X(a.panel_radius,0,28,n.shape.panel_radius),bubble_radius:X(a.bubble_radius,0,24,n.shape.bubble_radius),panel_width:X(a.panel_width,320,480,n.shape.panel_width),panel_height:X(a.panel_height,480,720,n.shape.panel_height),position:Z(a.position,[`bottom-right`,`bottom-left`],n.shape.position),offset_x:X(a.offset_x,8,48,n.shape.offset_x),offset_y:X(a.offset_y,8,48,n.shape.offset_y),launcher_shape:Z(a.launcher_shape,[`circle`,`rounded`,`square`,`pill`],n.shape.launcher_shape),launcher_size:X(a.launcher_size,48,72,n.shape.launcher_size),launcher_icon:Z(a.launcher_icon,[`chat`,`sparkle`,`help`,`headset`,`logo`],n.shape.launcher_icon),launcher_label:Q(a.launcher_label,24,n.shape.launcher_label),header_style:Z(a.header_style,[`solid`,`gradient`,`minimal`],n.shape.header_style),density:Z(a.density,[`compact`,`comfortable`],n.shape.density),shadow:Z(a.shadow,[`none`,`soft`,`strong`],n.shape.shadow),panel_style:Z(a.panel_style,[`solid`,`glass`],n.shape.panel_style)},branding:{logo_url:rr(o.logo_url),avatar:{kind:Z(s.kind,[`initials`,`logo`,`image`],n.branding.avatar.kind),url:rr(s.url),initials:Q(s.initials,2,n.branding.avatar.initials)},subtitle:Q(o.subtitle,60,n.branding.subtitle),input_placeholder:Q(o.input_placeholder,80,n.branding.input_placeholder),starter_questions:l,show_branding:typeof o.show_branding!=`boolean`||o.show_branding},behavior:sr(e.behavior)}}function $(e,t){return typeof e==`boolean`?e:t}function or(e){if(!Array.isArray(e))return[];let t=[];for(let n of e){if(typeof n!=`string`)continue;let e=n.trim();if(e&&an.test(e)&&!t.includes(e)&&(t.push(e),t.length>=20))break}return t}function sr(e){let t=tr();if(!Y(e))return t;let n=Y(e.teaser)?e.teaser:{},r=Y(e.page_rules)?e.page_rules:{};return{teaser:{enabled:$(n.enabled,t.teaser.enabled),delay_seconds:X(n.delay_seconds,0,60,t.teaser.delay_seconds),text:Q(n.text,140,t.teaser.text),frequency:Z(n.frequency,[`session`,`day`,`always`],t.teaser.frequency)},sound:$(e.sound,t.sound),mobile_fullscreen:$(e.mobile_fullscreen,t.mobile_fullscreen),hide_on_mobile:$(e.hide_on_mobile,t.hide_on_mobile),page_rules:{mode:Z(r.mode,[`all`,`only`,`except`],t.page_rules.mode),paths:or(r.paths)}}}function cr(e=`light`,t){let n=ar(t),r=e===`dark`,i=r?`#0A0D12`:`#F8F9FB`,a=r?`#11161F`:`#FFFFFF`,o=r?`#1F2737`:`#E2E6EF`,s=r?`#EEF2F8`:`#0B0F19`,c=r?`#94A3B8`:`#4E586D`,l=n.colors?.primary||(r?`#38BDF8`:`#0B7285`),u=`${Math.max(4,Math.min(20,n.shape?.panel_radius??10))}px`;return`
    :host {
      display: block;
      font-family: "IBM Plex Sans", system-ui, -apple-system, sans-serif;
      color: ${s};
      box-sizing: border-box;
    }
    *, *::before, *::after { box-sizing: border-box; }
    .ds-root {
      background: ${i};
      border: 1px solid ${o};
      border-radius: ${u};
      padding: 16px;
      color: ${s};
    }
    .ds-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 12px;
    }
    .ds-title {
      font-size: 13px;
      font-weight: 600;
      letter-spacing: -0.01em;
      margin: 0;
    }
    .ds-badge {
      font-size: 11px;
      font-weight: 500;
      color: ${c};
      border: 1px solid ${o};
      border-radius: 999px;
      padding: 2px 8px;
      background: ${a};
    }
    .ds-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
      gap: 12px;
    }
    .ds-card {
      background: ${a};
      border: 1px solid ${o};
      border-radius: ${u};
      padding: 14px;
    }
    .ds-kpi-label {
      font-size: 12px;
      color: ${c};
      margin: 0 0 6px;
    }
    .ds-kpi-value {
      font-size: 24px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.02em;
      margin: 0;
      color: ${s};
    }
    .ds-kpi-unit {
      font-size: 12px;
      font-weight: 500;
      color: ${c};
      margin-left: 4px;
    }
    .ds-form {
      display: flex;
      gap: 8px;
    }
    .ds-input {
      flex: 1;
      height: 38px;
      padding: 0 12px;
      border-radius: 8px;
      border: 1px solid ${o};
      background: ${a};
      color: ${s};
      font-size: 13px;
      outline: none;
    }
    .ds-input:focus {
      border-color: ${l};
      box-shadow: 0 0 0 2px color-mix(in srgb, ${l} 22%, transparent);
    }
    .ds-btn {
      height: 38px;
      padding: 0 14px;
      border-radius: 8px;
      border: 1px solid transparent;
      background: ${l};
      color: ${r?`#061018`:`#FFFFFF`};
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }
    .ds-btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .ds-state {
      font-size: 12px;
      color: ${c};
      padding: 12px 0;
    }
    .ds-error {
      font-size: 12px;
      color: ${r?`#F87171`:`#C8243F`};
      background: ${r?`rgba(248,113,113,0.08)`:`rgba(200,36,63,0.06)`};
      border: 1px solid ${r?`rgba(248,113,113,0.28)`:`rgba(200,36,63,0.2)`};
      border-radius: 8px;
      padding: 10px 12px;
      margin-top: 10px;
    }
    .ds-answer {
      margin-top: 12px;
      background: ${a};
      border: 1px solid ${o};
      border-radius: ${u};
      padding: 12px;
      font-size: 13px;
    }
    .ds-table-wrap {
      overflow-x: auto;
      margin-top: 8px;
    }
    table.ds-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12px;
      font-family: "JetBrains Mono", ui-monospace, monospace;
    }
    table.ds-table th, table.ds-table td {
      text-align: left;
      padding: 6px 8px;
      border-bottom: 1px solid ${o};
      font-variant-numeric: tabular-nums;
    }
    table.ds-table th {
      color: ${c};
      font-weight: 600;
    }
    .ds-footer {
      margin-top: 12px;
      padding-top: 8px;
      border-top: 1px solid ${o};
      font-size: 11px;
      color: ${c};
      text-align: right;
    }
    .ds-footer a {
      color: inherit;
      font-weight: 600;
      text-decoration: none;
    }
    .ds-footer a:hover {
      color: ${l};
      text-decoration: underline;
    }
  `}var lr=class extends HTMLElement{root;mountNode;styleNode;constructor(){super(),this.root=this.attachShadow({mode:`open`}),this.styleNode=document.createElement(`style`),this.mountNode=document.createElement(`div`),this.root.appendChild(this.styleNode),this.root.appendChild(this.mountNode)}connectedCallback(){this.renderComponent()}attributeChangedCallback(){this.isConnected&&this.renderComponent()}getTheme(){return this.getAttribute(`theme`)===`dark`?`dark`:`light`}renderComponent(){}},ur=class extends lr{static get observedAttributes(){return[`api-base`,`session-token`,`dashboard-id`,`title`,`theme`]}renderComponent(){let e=this.getAttribute(`dashboard-id`),t=e?Number(e):null;this.styleNode.textContent=cr(this.getTheme()),L(y(nn,{apiBase:this.getAttribute(`api-base`)||``,sessionToken:this.getAttribute(`session-token`)||``,dashboardId:Number.isFinite(t)?t:null,title:this.getAttribute(`title`)||`KPI Overview`}),this.mountNode)}},dr=class extends lr{static get observedAttributes(){return[`api-base`,`session-token`,`placeholder`,`theme`]}renderComponent(){this.styleNode.textContent=cr(this.getTheme()),L(y(rn,{apiBase:this.getAttribute(`api-base`)||``,sessionToken:this.getAttribute(`session-token`)||``,placeholder:this.getAttribute(`placeholder`)||void 0}),this.mountNode)}};function ei(){typeof customElements<`u`&&(customElements.get(`dataspeak-kpi-dashboard`)||customElements.define(`dataspeak-kpi-dashboard`,ur),customElements.get(`dataspeak-ask-bar`)||customElements.define(`dataspeak-ask-bar`,dr))}return ei(),e.DataSpeakAskBarElement=dr,e.DataSpeakKpiDashboardElement=ur,e.registerEmbedElements=ei,e})({});