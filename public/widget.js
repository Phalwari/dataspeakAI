var DataSpeakAIWidget=(function(e){Object.defineProperty(e,Symbol.toStringTag,{value:`Module`});var t,n,r,i,a,o,s,c,l,u,d=Symbol.for(`pv`),f={},p=[],m=/^m(i|n|o|s|text|space)$/,h=Array.isArray,g=p.slice,_=Object.assign;function v(e){e&&e.parentNode&&e.remove()}function y(e,t,n){var r,i,a,o={},s=arguments.length;for(a in t)a==`key`?r=t[a]:a==`ref`&&typeof e!=`function`?i=t[a]:o[a]=t[a];return s>2&&(o.children=s>3?g.call(arguments,2):n),b(e,o,r,i,null)}function b(e,r,i,a,o){var s={type:e,props:r,key:i,ref:a,__k:null,__:null,__b:0,__e:null,__c:null,constructor:d,__v:o||++n,__i:-1,__u:0};return!o&&t.vnode&&t.vnode(s),s}function x(e){return e.children}function S(e,t){this.props=e,this.context=t,this.__g=0}function C(e,t){if(t!=null){for(var n;t<e.__k.length;t++)if((n=e.__k[t])&&n.__e)return n.__e;if(typeof e.type!=`function`||e.props.__P)return null}return e.__&&C(e.__,e.__i+1)}function w(e){(8&e.__g||(e.__g|=8,r.push(e),a++))&&i==t.debounceRendering||((i=t.debounceRendering)||queueMicrotask)(T)}function T(){try{for(var e,n,s,c,l,u,f,p=1;r.length;)if(t.__k&&t.__k(),r.length>p&&r.sort(o),e=r.shift(),p=r.length,e&&8&e.__g&&(l=e.__P)&&(c=(n=e.__v).__e,u=[],f=[],(s=_({constructor:d},n)).__v=n.__v+1,t.vnode&&t.vnode(s),j(l,s,n,e.__n,l.namespaceURI,32&n.__u?[c]:null,u,c||C(n),32&n.__u,f),s.__v=n.__v,s.__.__k[s.__i]=s,N(u,s,f),n.__=n.__e=null,s.__e!=c))for(;(s=s.__)&&s.__c&&!s.props.__P;)s.__e=null,s.__k.some(function(e){return e&&(s.__e=e.__e)})}finally{(a=r.length)&&(i||queueMicrotask)(T)}}function ee(e,t,n,r,i,a,o,s,c,l,u){var d,m,g,_,v,y,b,x=r.__k||p;for(h(t)||(t=[t]),c=E(n,t,x,c,y=t.length),d=0;d<y;d++)(g=n.__k[d])!=null&&(m=~g.__i&&x[g.__i]||f,g.__i=d,b=j(e,g,m,i,a,o,s,c,l,u),_=g.__e,(m.ref!=g.ref||8&m.__u)&&(m.ref&&P(m.ref,null,g,m),g.ref&&u.push(g.ref,g.__c||_,g)),v||=_,!(4&g.__u)||g.__v&&c&&c==m.__e&&typeof g.type==`function`?typeof g.type==`function`&&b!==void 0?c=b:_&&(c=_.nextSibling):c=D(g,c,e,!m.__v),m.__&&(m.__=m.__e=null),g.__u&=-21);return n.__e=v,c}function E(e,t,n,r,i){var a,o,s,c,l,u,f,p,m,g=n.length,_=g,v=0,y=0,S=e.__k=Array(i);for(a=0;a<i;a++)(o=t[a])!=null&&typeof o!=`boolean`&&typeof o!=`function`?(typeof o!=`object`||o.constructor===String?o=S[a]=b(null,o):h(o)?o=S[a]=b(x,{children:o}):o.constructor===d&&o.__b?o=S[a]=b(o.type,o.props,o.key,o.ref,o.__v):S[a]=o,c=a+v,o.__=e,o.__b=e.__b+1,s=null,~(l=o.__i=O(o,n,c,_))&&(_--,(s=n[l])&&(s.__u|=2)),s&&s.__v?(o.__u|=16,l==c-1?v--:l==c+1?v++:l!=c&&(l>c?v--:v++,y=1)):(~l||(i>g?v--:i<g&&v++),typeof o.type!=`function`&&(o.__u|=4))):S[a]=null;if(y){for(u=[],f=[],a=0;a<i;a++)if((o=S[a])&&16&o.__u){for(v=0,p=u.length;v<p;)u[m=v+p>>1]<o.__i?v=m+1:p=m;u[v]=o.__i,f[a]=v+1}for(v=u.length;a--;)f[a]&&(f[a]==v?v--:S[a].__u|=4)}if(_)for(a=0;a<g;a++)!(s=n[a])||2&s.__u||(s.__e==r&&(r=C(s)),F(s,s));return r}function D(e,t,n,r){var i,a,o,s,c;if(typeof e.type==`function`){if(e.props.__P)return t;if(i=e.__k)for(a=0;a<i.length;a++)(o=i[a])&&(o.__=e,t=D(o,t,n,!1));return t}for(t&&!t.parentNode&&(t=C(e))&&!t.parentNode&&(t=null),s=e.__e,c=t;c&&c.nodeType==8;)c=c.nextSibling;for(s!=c&&(!r&&n.moveBefore&&s.parentNode?n.moveBefore(s,t):n.insertBefore(s,t||null)),t=s;(t&&=t.nextSibling)&&t.nodeType==8&&!t.data.startsWith(`$s`););return t}function O(e,t,n,r){var i,a=e.key,o=e.type,s=t[n],c=s&&!(2&s.__u);if(s===null&&a==null||c&&a==s.key&&o==s.type)return n;if(r>+!!c){for(i=n-1;i>=0;i--)if((s=t[i])&&!(2&s.__u)&&a==s.key&&o==s.type)return i;for(i=n+1;i<t.length;i++)if((s=t[i])&&!(2&s.__u)&&a==s.key&&o==s.type)return i}return-1}function k(e,t,n){n??=``,t[0]==`-`?e.setProperty(t,n):e[t]=n}function A(e,t,n,r,i){var a,o;if(t==`style`){if(typeof n==`string`)e.style.cssText=n;else{if(typeof r==`string`&&(e.style.cssText=r=``),r)for(t in r)n&&t in n||k(e.style,t);if(n)for(t in n)r&&n[t]===r[t]||k(e.style,t,n[t])}}else if(t[0]==`o`&&t[1]==`n`)typeof n!=`function`&&(n=null),(e.__e||={})[t]=n,n&&typeof r==`function`||(o=u[t]||(u[t]=te(t)),(e.__a||={})[t]=l,a=t!=(t=t.replace(c,`$1`)),(t=t.slice(2))[0]<`a`&&(t=t.toLowerCase()),n?e.addEventListener(t,o,a):e.removeEventListener(t,o,a));else{if(i==`http://www.w3.org/2000/svg`)t=t.replace(/xlink(H|:h)/,`h`).replace(/sName$/,`s`);else if(t!=`width`&&t!=`height`&&t!=`href`&&t!=`list`&&t!=`form`&&t!=`tabIndex`&&t!=`download`&&t!=`rowSpan`&&t!=`colSpan`&&t!=`role`&&t!=`popover`&&t in e)try{e[t]=n??``;return}catch{}if(typeof n==`function`)return;n==null||!1===n&&t[4]!=`-`?e.removeAttribute(t):e.setAttribute(t,t==`popover`&&n==1?``:n)}}function te(e){return function(n){var r=this.__e;if(r){if(r=r[e],n[s]==null)n[s]=l++;else if(n[s]<this.__a[e])return;return r(t.event?t.event(n):n)}}}function j(e,n,r,i,a,o,s,c,l,u){var f,m,h,g,y,b,w,T,E,D,O,k,A,te,j,N,P,I,L=n.type;if(n.constructor!==d)return null;128&r.__u&&(l=32&r.__u,f=r.__c.__z)&&(n.__u|=l,m=o=[],f.nodeType==8?c=M(f,o):o.push(f),c=o[0]||c),(f=t.__b)&&f(n);e:if(typeof L==`function`){h=s.length;try{if(T=n.props,E=(f=L.prototype)&&f.render,D=(f=L.contextType)&&i[f.__c],O=f?D?D.props.value:f.__:i,(g=r.__c)?(n.__c=g,2&g.__g&&(g.__g|=1)):(E?n.__c=g=new L(T,O):(n.__c=g=new S(T,O),g.constructor=L,g.render=ie),D&&D.sub(g),g.state||(g.state={}),g.__n=i,g.__g|=8,g.__h=[],g.__k=[]),E&&(g.__s||(g.__s=g.state),L.getDerivedStateFromProps&&(g.__s==g.state&&(g.__s=_({},g.__s)),_(g.__s,L.getDerivedStateFromProps(T,g.__s)))),y=g.props,b=g.state,g.__v=n,r.__c){if(T!==y&&E&&!L.getDerivedStateFromProps&&g.componentWillReceiveProps&&g.componentWillReceiveProps(T,O),n.__v==r.__v&&!(8&g.__g)||!(4&g.__g)&&g.shouldComponentUpdate&&!1===g.shouldComponentUpdate(T,g.__s,O)){n.__v!=r.__v&&(g.props=T,g.state=g.__s,g.__g&=-9),n.__e=r.__e,n.__k=r.__k,n.__k.some(function(e){e&&(e.__=n)}),p.push.apply(g.__h,g.__k),g.__k=[],g.__h.length&&s.push(g),c=C(r);break e}g.componentWillUpdate&&g.componentWillUpdate(T,g.__s,O),E&&g.componentDidUpdate&&g.__h.push(function(){g.componentDidUpdate(y,b,w)})}else E&&!L.getDerivedStateFromProps&&g.componentWillMount&&g.componentWillMount(),E&&g.componentDidMount&&g.__h.push(g.componentDidMount);g.context=O,g.props=T,g.__P=e,g.__g&=-5,k=t.__r,A=E?1:25;do g.__g&=-9,k&&k(n),f=g.render(g.props,g.state=g.__s,g.context);while(8&g.__g&&--A);E&&(p.push.apply(g.__h,g.__k),g.__k=[]),g.state=g.__s,g.getChildContext&&(i=_({},i,g.getChildContext())),E&&r.__c&&g.getSnapshotBeforeUpdate&&(w=g.getSnapshotBeforeUpdate(y,b)),te=f&&f.type===x&&f.key==null?f.props.children:f,T.__P&&(f=c,a=(e=T.__P).namespaceURI,l=o=null,r.props&&r.props.__P!=e&&(r.__k.some(function(e){e&&F(e,e)}),r.__k=null),c=r.__k&&C(r,0)),c=ee(e,te,n,r,i,a,o,s,c,l,u),T.__P&&(n.__e=null,c=f),n.__u&=-161,m&&m.some(v),g.__h.length&&s.push(g),1&g.__g&&(g.__g&=-4)}catch(e){if(s.length=h,n.__v=null,l||o){if(e&&e.then){if(n.__u|=128|l,o){for(~(P=o.indexOf(c||void 0))||(P=o.length);(I=o[P-1])&&I.nodeType==8;)P--;for(;P<o.length;P++)if(I=o[P]){if(o[P]=null,j){if(I==N)break}else{if(I.nodeType!=8)break;I.data.startsWith(`$s`)&&(N=M(j=I))}}}if(!j){for(;c&&c.nodeType==8&&c.nextSibling;)c=c.nextSibling;j=c}(f=M(j=n.__c.__z||(n.__c.__z=j)))?(n.__e=j,c=f):n.__e=c,c&&=c.nextSibling}else o&&o.some(v)}else n.__e=r.__e;n.__k||=r.__k||[],n.__k.some(function(e){e&&(e.__=n)}),e&&e.then||ne(n),(f=r.__c)&&f.__v!=n&&((n.__c=f).__v=n),t.__e(e,n,r)}}else c=n.__e=re(r.__e,n,r,i,a,o,s,l,u,e);return(f=t.diffed)&&f(n),c}function M(e,t){if(e&&e.nodeType==8&&e.data.startsWith(`$s`))for(var n=1;e=e.nextSibling;){if(e.nodeType==8){if(e.data.startsWith(`$s`))n++;else if(e.data.startsWith(`/$s`)&&!--n)return e}t&&t.push(e)}}function ne(e){e&&(e.__c&&(e.__c.__g|=4),e.__k&&e.__k.some(ne))}function N(e,n,r){for(var i=0;i<r.length;)P(r[i++],r[i++],r[i++]);t.__c&&t.__c(n,e),e.some(function(n){try{e=n.__h,n.__h=[],e.some(function(e){e.call(n)})}catch(e){t.__e(e,n.__v)}})}function re(e,n,r,i,a,o,s,c,l,u){var d,p,h,_,y,b,x,S,w=r.props||f,T=n.props,E=n.type;if(E==`svg`?a=`http://www.w3.org/2000/svg`:E==`math`?a=`http://www.w3.org/1998/Math/MathML`:a||=`http://www.w3.org/1999/xhtml`,o){for(d=0;d<o.length;d++)if((y=o[d])&&(E?y.localName==E:y.nodeType==3)){e=y,o[d]=null;break}}if(!e){if(S=u.ownerDocument||document,!E)return S.createTextNode(T);e=S.createElementNS(a,E,T.is?T:u),c&&=(t.__m&&t.__m(n,o),!1),o=null}if(E){if(u=E==`template`&&e.content||e,o=E==`textarea`&&T.defaultValue!=null?null:o&&g.call(u.childNodes),!c&&o)for(w={},d=0;d<e.attributes.length;d++)w[(y=e.attributes[d]).name]=y.value;for(d in w)y=w[d],d==`dangerouslySetInnerHTML`?h=y:d==`children`||d in T||d==`value`&&`defaultValue`in T||d==`checked`&&`defaultChecked`in T||A(e,d,null,y,a);for(d in T)y=T[d],d==`children`?_=y:d==`dangerouslySetInnerHTML`?p=y:d==`value`?b=y:d==`checked`?x=y:c&&typeof y!=`function`||w[d]===y||A(e,d,y,w[d],a);p?(c||h&&(p.__html==h.__html||p.__html==e.innerHTML)||(e.innerHTML=p.__html),n.__k=[]):(h&&(e.textContent=``),(E==`foreignObject`||a==`http://www.w3.org/1998/Math/MathML`&&m.test(E))&&(a=`http://www.w3.org/1999/xhtml`),ee(u,_,n,r,i,a,o,s,o?o[0]:r.__k&&C(r,0),c,l),o&&o.some(v)),c&&E!=`textarea`||(d=`value`,E==`progress`&&b==null?e.removeAttribute(d):b==null||b===e[d]&&(E!=`progress`||b)||A(e,d,b,w[d],a),d=`checked`,x!=null&&x!=e[d]&&A(e,d,x,w[d],a))}else w===T||c&&e.data==T||(e.data=T);return e}function P(e,n,r,i){try{typeof e==`function`?n?n.__x=e(n)||1:(i&&=i.__c||i.__e)&&(n=i.__x)&&(i.__x=null,typeof n==`function`?n():e(null)):e.current=n}catch(e){t.__e(e,r)}}function F(e,n,r){var i,a,o,s;if(t.unmount&&t.unmount(e),!(i=e.ref)||i.current&&i.current!=e.__e||P(i,null,n,e),i=e.__c){if(i.componentWillUnmount)try{i.componentWillUnmount()}catch(e){t.__e(e,n)}i.__P=i.__n=null}if(i=e.__k)for(s=0;s<i.length;s++)i[s]&&F(i[s],n,typeof e.type!=`function`||r&&!e.props.__P);r||((i=e.__c)&&(i=i.__z)&&(a=M(i,o=[]))&&(i==e.__e&&o.some(v),v(a),v(i)),v(e.__e)),e.__e=e.__c=e.__=null}function ie(e,t,n){return this.constructor(e,n)}function I(e,n){var r,i,a,o;t.__&&t.__(e,n),n.nodeType==9&&(n=n.documentElement),i=(r=e&&32&e.__u)?null:n.__k,n.__k=b(x,{children:[e]}),a=[],o=[],j(n,n.__k,i||f,f,n.namespaceURI,i?null:n.firstChild?g.call(n.childNodes):null,a,i?i.__e:n.firstChild,r,o),N(a,n.__k,o),n.__k.props.children=null}t={__e:function(e,t,n,r){for(var i,o,s;t=t.__;)if((i=t.__c)&&(t=i.__v)&&!(1&i.__g)){i.__g|=4;try{if((s=(o=i.constructor)&&o.getDerivedStateFromError)&&i.setState(o.getDerivedStateFromError(e)),i.componentDidCatch&&(i.componentDidCatch(e,r||{}),s=1),s&&8&i.__g)return void(i.__g|=2)}catch(t){e=t}}throw a=0,e}},n=0,S.prototype.setState=function(e,t){var n=this.__s;n&&n!=this.state||(n=this.__s=_({},this.state)),typeof e==`function`&&(e=e(_({},n),this.props)),e&&(_(n,e),this.__v&&(t&&this.__k.push(t),w(this)))},S.prototype.forceUpdate=function(e){this.__v&&(this.__g|=4,e&&this.__h.push(e),w(this))},S.prototype.render=x,r=[],a=0,o=function(e,t){return e.__v.__b-t.__v.__b},s=Symbol(),c=/(PointerCapture)$|Capture$/i,l=0,u={};var L=/^\/[A-Za-z0-9._~\-/%*]{0,199}$/,R=[`Inter`,`Roboto`,`Open Sans`,`Lato`,`Montserrat`,`Poppins`,`Nunito`,`Source Sans 3`,`Raleway`,`Work Sans`,`DM Sans`,`Manrope`,`Plus Jakarta Sans`,`Outfit`,`Rubik`,`Merriweather`,`Playfair Display`,`Lora`,`IBM Plex Sans`,`Space Grotesk`],ae=[`system-sans`,`system-serif`,`system-mono`],z=`-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`,oe={"system-sans":z,"system-serif":`Georgia, "Times New Roman", Times, serif`,"system-mono":`ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`},B=/^#[0-9a-fA-F]{6}$/,V=/^[A-Za-z0-9 \-]{1,40}$/,se=/^\/api\/widget\/assets\/[0-9a-f]{32}\.(png|jpg|webp|gif)$/,ce=`#3b82f6`;function le(e=ce){let t=B.test(e)?e.toLowerCase():ce;return{version:1,preset:null,mode:`light`,colors:{primary:t,header_bg:t,header_text:`#ffffff`,background:`#ffffff`,bot_bubble:`#f3f4f6`,bot_text:`#111827`,user_bubble:t,user_text:`#ffffff`,input_bg:`#ffffff`,border:`#e5e7eb`,launcher_bg:t,launcher_icon:`#ffffff`},typography:{font:`system-sans`,base_size:14,heading_weight:650},shape:{panel_radius:22,bubble_radius:16,panel_width:384,panel_height:600,position:`bottom-right`,offset_x:24,offset_y:24,launcher_shape:`circle`,launcher_size:58,launcher_icon:`chat`,launcher_label:`Chat with us`,header_style:`gradient`,density:`comfortable`,shadow:`soft`,panel_style:`solid`},branding:{logo_url:null,avatar:{kind:`initials`,url:null,initials:`AI`},subtitle:`Online`,input_placeholder:`Ask a question...`,starter_questions:[],show_branding:!0},behavior:ue()}}function ue(){return{teaser:{enabled:!1,delay_seconds:5,text:``,frequency:`session`},sound:!1,mobile_fullscreen:!0,hide_on_mobile:!1,page_rules:{mode:`all`,paths:[]}}}function H(e){return typeof e==`object`&&!!e&&!Array.isArray(e)}function de(e,t){return typeof e==`string`&&B.test(e.trim())?e.trim().toLowerCase():t}function U(e,t,n,r){let i=typeof e==`number`?e:typeof e==`string`?Number(e):NaN;return Number.isFinite(i)?Math.min(n,Math.max(t,Math.round(i))):r}function W(e,t,n){return typeof e==`string`&&t.includes(e)?e:n}function G(e,t,n){return typeof e==`string`?e.trim().slice(0,t):n}function K(e){if(typeof e!=`string`)return null;let t=e.trim();if(!t||t.length>500)return null;if(se.test(t))return t;if(/["'<>\\\s()]/.test(t))return null;try{let e=new URL(t);return e.protocol!==`https:`&&e.protocol!==`http:`||e.username||e.password?null:t}catch{return null}}function q(e){return typeof e==`string`?ae.includes(e)?!0:e.startsWith(`google:`)?R.includes(e.slice(7)):e.startsWith(`site:`)?V.test(e.slice(5)):!1:!1}function et(e,t=ce){let n=le(de(H(e)&&H(e.colors)?e.colors.primary:void 0,t));if(!H(e))return n;let r=H(e.colors)?e.colors:{},i=H(e.typography)?e.typography:{},a=H(e.shape)?e.shape:{},o=H(e.branding)?e.branding:{},s=H(o.avatar)?o.avatar:{},c={...n.colors};for(let e of Object.keys(c))c[e]=de(r[e],n.colors[e]);let l=Array.isArray(o.starter_questions)?o.starter_questions.filter(e=>typeof e==`string`&&e.trim()!==``).map(e=>e.trim().slice(0,100)).slice(0,4):[];return{version:1,preset:typeof e.preset==`string`?e.preset.slice(0,40):null,mode:W(e.mode,[`light`,`dark`,`auto`],n.mode),colors:c,typography:{font:q(i.font)?i.font:n.typography.font,base_size:U(i.base_size,13,17,n.typography.base_size),heading_weight:U(i.heading_weight,500,800,n.typography.heading_weight)},shape:{panel_radius:U(a.panel_radius,0,28,n.shape.panel_radius),bubble_radius:U(a.bubble_radius,0,24,n.shape.bubble_radius),panel_width:U(a.panel_width,320,480,n.shape.panel_width),panel_height:U(a.panel_height,480,720,n.shape.panel_height),position:W(a.position,[`bottom-right`,`bottom-left`],n.shape.position),offset_x:U(a.offset_x,8,48,n.shape.offset_x),offset_y:U(a.offset_y,8,48,n.shape.offset_y),launcher_shape:W(a.launcher_shape,[`circle`,`rounded`,`square`,`pill`],n.shape.launcher_shape),launcher_size:U(a.launcher_size,48,72,n.shape.launcher_size),launcher_icon:W(a.launcher_icon,[`chat`,`sparkle`,`help`,`headset`,`logo`],n.shape.launcher_icon),launcher_label:G(a.launcher_label,24,n.shape.launcher_label),header_style:W(a.header_style,[`solid`,`gradient`,`minimal`],n.shape.header_style),density:W(a.density,[`compact`,`comfortable`],n.shape.density),shadow:W(a.shadow,[`none`,`soft`,`strong`],n.shape.shadow),panel_style:W(a.panel_style,[`solid`,`glass`],n.shape.panel_style)},branding:{logo_url:K(o.logo_url),avatar:{kind:W(s.kind,[`initials`,`logo`,`image`],n.branding.avatar.kind),url:K(s.url),initials:G(s.initials,2,n.branding.avatar.initials)},subtitle:G(o.subtitle,60,n.branding.subtitle),input_placeholder:G(o.input_placeholder,80,n.branding.input_placeholder),starter_questions:l,show_branding:typeof o.show_branding!=`boolean`||o.show_branding},behavior:rt(e.behavior)}}function tt(e,t){return typeof e==`boolean`?e:t}function nt(e){if(!Array.isArray(e))return[];let t=[];for(let n of e){if(typeof n!=`string`)continue;let e=n.trim();if(e&&L.test(e)&&!t.includes(e)&&(t.push(e),t.length>=20))break}return t}function rt(e){let t=ue();if(!H(e))return t;let n=H(e.teaser)?e.teaser:{},r=H(e.page_rules)?e.page_rules:{};return{teaser:{enabled:tt(n.enabled,t.teaser.enabled),delay_seconds:U(n.delay_seconds,0,60,t.teaser.delay_seconds),text:G(n.text,140,t.teaser.text),frequency:W(n.frequency,[`session`,`day`,`always`],t.teaser.frequency)},sound:tt(e.sound,t.sound),mobile_fullscreen:tt(e.mobile_fullscreen,t.mobile_fullscreen),hide_on_mobile:tt(e.hide_on_mobile,t.hide_on_mobile),page_rules:{mode:W(r.mode,[`all`,`only`,`except`],t.page_rules.mode),paths:nt(r.paths)}}}function it(e,t){if(!B.test(t))return e;let n=t.toLowerCase(),r=e.colors.primary,i={...e.colors};for(let e of Object.keys(i))i[e]===r&&(i[e]=n);return i.primary=n,{...e,colors:i}}function at(e){return oe[e]?oe[e]:e.startsWith(`google:`)&&q(e)?`"${e.slice(7)}", ${z}`:e.startsWith(`site:`)&&q(e)?`"${e.slice(5)}", ${z}`:z}function ot(e){return!e.startsWith(`google:`)||!q(e)?null:`https://fonts.googleapis.com/css2?family=${e.slice(7).replace(/ /g,`+`)}:wght@400;500;600;700;800&display=swap`}function st(e,t=document){let n=ot(e);if(!n||!t.head)return;let r=`dataspeak-font-${e.slice(7).replace(/[^A-Za-z0-9]/g,`-`).toLowerCase()}`;if(t.getElementById(r))return;let i=t.createElement(`link`);i.id=r,i.rel=`stylesheet`,i.href=n,t.head.appendChild(i)}function ct(e,t){return e?e.startsWith(`/api/widget/assets/`)?`${t.replace(/\/+$/,``)}${e}`:e:null}var lt=`dataspeak_widget_`,ut=new Map;function dt(e){if(!e)return null;try{let t=JSON.parse(e);if(!t||typeof t.session_token!=`string`||!t.session_token)return null;let n=Number(t.expires_in);return{sessionToken:t.session_token,expiresAt:Date.now()+(Number.isFinite(n)?n:0)*1e3,tenantId:Number(t.tenant_id),conversationId:Number(t.conversation_id)}}catch{return null}}function en(e,t){ut.set(e,t)}function tn(e){return ut.get(e)||null}function nn(e){let t=tn(e);if(t)return t;try{let t=localStorage.getItem(`${lt}${e}`);if(!t)return null;let n=JSON.parse(t);return Date.now()>n.expiresAt-6e4?(localStorage.removeItem(`${lt}${e}`),null):n}catch{return null}}function rn(e,t){try{localStorage.setItem(`${lt}${e}`,JSON.stringify(t))}catch{}}function an(e){try{localStorage.removeItem(`${lt}${e}`)}catch{}}function on(e,t=6e5){return Date.now()>e.expiresAt-t}async function sn(e,t,n,r){let i=tn(t);if(i){if(Date.now()<i.expiresAt-5e3)return i;throw Error(`Preview session expired. Click Reload to start a new preview.`)}let a=`${e.replace(/\/+$/,``)}/api/widget/session`,o=await fetch(a,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify({public_key:t,conversation_id:n,continuity_token:r})});if(!o.ok){let e=`Failed to initialize session`;try{e=(await o.json()).detail||e}catch{}throw Error(e)}let s=await o.json(),c={sessionToken:s.session_token,expiresAt:Date.now()+s.expires_in*1e3,tenantId:s.tenant_id,conversationId:s.conversation_id,continuityToken:s.continuity_token};return rn(t,c),c}async function cn(e,t,n){if(tn(t))return await sn(e,t);let r=n||nn(t);if(!r)return await sn(e,t);if(on(r))try{return await sn(e,t,r.conversationId,r.continuityToken)}catch(n){return console.warn(`[Widget] Proactive session renewal failed, attempting existing session:`,n),Date.now()<r.expiresAt-3e4?r:await sn(e,t)}return r}function ln(e,t,n){let r={...e};for(let[e,n]of Object.entries(t))n!=null&&n!==``&&(r[e]=n);let i={...r,...n},a=n.appearance??t.appearance??e.appearance,o=et(a,i.themeColor);n.themeColor&&(o=it(o,n.themeColor));let s=n.position??(a?void 0:i.position);return(s===`bottom-left`||s===`bottom-right`)&&(o={...o,shape:{...o.shape,position:s}}),i.appearance=o,i.themeColor=o.colors.primary,i.position=o.shape.position,i}async function un(e,t){try{let n=`${e.replace(/\/+$/,``)}/api/widget/config?key=${encodeURIComponent(t)}`,r=tn(t),i=await fetch(n,r?{headers:{Authorization:`Bearer ${r.sessionToken}`}}:void 0);if(!i.ok)return{};let a=await i.json();return{themeColor:a.theme_color,widgetTitle:a.widget_title,greetingMessage:a.greeting_message,position:a.position,appearance:a.appearance?et(a.appearance,a.theme_color):void 0}}catch{return{}}}function dn(e){let t=e.trim();if(!t.startsWith(`data:`))return null;let n=t.slice(5).trim();if(!n||n===`[DONE]`)return null;try{return JSON.parse(n)}catch{return null}}var er=class{buffer=``;feed(e){this.buffer+=e;let t=this.buffer.split(`

`);this.buffer=t.pop()||``;let n=[];for(let e of t){let t=dn(e);t&&n.push(t)}return n}flush(){if(!this.buffer.trim())return[];let e=dn(this.buffer);return this.buffer=``,e?[e]:[]}};async function tr(e,t,n,r,i,a,o,s){let c=`${e.replace(/\/+$/,``)}/api/chat/widget`;try{let e=await fetch(c,{method:`POST`,signal:s,headers:{"Content-Type":`application/json`,Authorization:`Bearer ${t}`,Accept:`text/event-stream`},body:JSON.stringify({query:n,session_token:t,conversation_id:r,stream:!0})});if(e.status===429){let t=e.headers.get(`Retry-After`),n=t?parseInt(t,10):5,r=`Too many requests. Please wait before asking again.`;try{let t=await e.json();t.detail&&(r=t.detail)}catch{}o(r,n);return}if(!e.ok){let t=`Failed to send message`;try{let n=await e.json();n.detail&&(t=n.detail)}catch{}o(t);return}if(!e.body){o(`No response received from assistant`);return}let l=e.body.getReader(),u=new TextDecoder(`utf-8`),d=new er;for(;;){if(s?.aborted){try{await l.cancel()}catch{}return}let{done:e,value:t}=await l.read();if(e)break;let n=u.decode(t,{stream:!0}),c=d.feed(n);for(let e of c){if(e.error){o(e.error);try{await l.cancel()}catch{}return}e.chunk&&i(e.chunk),e.done&&a({conversationId:e.conversation_id||r,messageId:e.message_id,sources:e.sources||[],replacedAnswer:typeof e.replaced_answer==`string`?e.replaced_answer:void 0,guardrailBlocked:e.guardrail_blocked})}}let f=d.flush();for(let e of f){if(e.error){o(e.error);return}e.chunk&&i(e.chunk),e.done&&a({conversationId:e.conversation_id||r,messageId:e.message_id,sources:e.sources||[],replacedAnswer:typeof e.replaced_answer==`string`?e.replaced_answer:void 0,guardrailBlocked:e.guardrail_blocked})}}catch(e){if(e.name===`AbortError`||s?.aborted)return;o(e.message||`Network connection error`)}}var nr={background:`#0f172a`,bot_bubble:`#1e293b`,bot_text:`#e2e8f0`,input_bg:`#111c33`,border:`#334155`};function rr(){return`
  --ds-bg: ${nr.background};
  --ds-bot-bubble: ${nr.bot_bubble};
  --ds-bot-text: ${nr.bot_text};
  --ds-input-bg: ${nr.input_bg};
  --ds-border: ${nr.border};`}function ir(e){let t=e.colors,n=e.shape,r=n.density===`compact`,i=n.shadow===`none`?`none`:n.shadow===`strong`?`0 40px 90px rgba(15, 23, 42, 0.38), 0 10px 24px rgba(15, 23, 42, 0.16), 0 0 0 1px rgba(15, 23, 42, 0.08)`:`0 28px 70px rgba(15, 23, 42, 0.24), 0 6px 18px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(15, 23, 42, 0.06)`,a=n.launcher_shape===`circle`||n.launcher_shape===`pill`?`999px`:n.launcher_shape===`rounded`?`${Math.round(n.launcher_size*.3)}px`:`8px`,o=n.position===`bottom-left`?`left`:`right`;return`
:host {
  --ds-primary: ${t.primary};
  --ds-header-bg: ${t.header_bg};
  --ds-header-text: ${t.header_text};
  --ds-bg: ${t.background};
  --ds-bot-bubble: ${t.bot_bubble};
  --ds-bot-text: ${t.bot_text};
  --ds-user-bubble: ${t.user_bubble};
  --ds-user-text: ${t.user_text};
  --ds-input-bg: ${t.input_bg};
  --ds-border: ${t.border};
  --ds-launcher-bg: ${t.launcher_bg};
  --ds-launcher-icon: ${t.launcher_icon};
  --ds-font: ${at(e.typography.font)};
  --ds-font-size: ${e.typography.base_size}px;
  --ds-heading-weight: ${e.typography.heading_weight};
  --ds-radius-panel: ${n.panel_radius}px;
  --ds-radius-bubble: ${n.bubble_radius}px;
  --ds-panel-w: ${n.panel_width}px;
  --ds-panel-h: ${n.panel_height}px;
  --ds-launcher-size: ${n.launcher_size}px;
  --ds-launcher-radius: ${a};
  --ds-offset-x: ${n.offset_x}px;
  --ds-offset-y: ${n.offset_y}px;
  --ds-panel-shadow: ${i};
  --ds-msg-pad: ${r?`12px 12px`:`18px 16px`};
  --ds-msg-gap: ${r?`8px`:`12px`};
  --ds-bubble-pad: ${r?`8px 12px`:`11px 14px`};
  --ds-side: ${o};
}
${e.mode===`dark`?`:host {${rr()}
}`:``}
${e.mode===`auto`?`@media (prefers-color-scheme: dark) {
  :host {${rr()}
  }
}`:``}
`}function ar(e){return e.shape.header_style===`minimal`?`
.dataspeak-header {
  background: var(--ds-bg);
  color: var(--ds-bot-text);
  border-bottom: 1px solid var(--ds-border);
}
.dataspeak-icon-btn { color: var(--ds-bot-text); }
.dataspeak-icon-btn:hover { background-color: color-mix(in srgb, var(--ds-bot-text) 8%, transparent); }
.dataspeak-icon-btn:focus-visible { outline-color: var(--ds-primary); }
.dataspeak-avatar {
  background: color-mix(in srgb, var(--ds-primary) 14%, transparent);
  color: var(--ds-primary);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ds-primary) 30%, transparent);
}`:e.shape.header_style===`solid`?`
.dataspeak-header { background: var(--ds-header-bg); }
.dataspeak-launcher, .dataspeak-send-btn, .dataspeak-msg-row.user .dataspeak-bubble { background-image: none !important; }`:``}function or(e){return e.shape.launcher_shape===`pill`?`
.dataspeak-launcher {
  width: auto;
  min-width: var(--ds-launcher-size);
  padding: 0 20px 0 16px;
  gap: 8px;
}
.dataspeak-launcher-label {
  display: inline;
  font-weight: 600;
  font-size: calc(var(--ds-font-size) + 0.5px);
  white-space: nowrap;
}`:``}function sr(e){return e.shape.panel_style===`glass`?`
@supports ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .dataspeak-panel {
    background: color-mix(in srgb, var(--ds-bg) 74%, transparent);
    -webkit-backdrop-filter: blur(18px) saturate(1.4);
    backdrop-filter: blur(18px) saturate(1.4);
    border: 1px solid color-mix(in srgb, #ffffff 45%, transparent);
  }
  .dataspeak-messages { background-color: transparent; }
  .dataspeak-footer { background: color-mix(in srgb, var(--ds-bg) 55%, transparent); }
}`:``}var cr=`(max-width: 480px)`;function lr(e,t,n){let r=`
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
    ${n}
  }`;if(t)return`
@media ${cr} {${r}
}`;let i=e.behavior;return`
@media ${cr} {${i.mobile_fullscreen?`${r}
  .dataspeak-header { padding-top: calc(16px + env(safe-area-inset-top, 0px)); }
  .dataspeak-footer { padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px)); }`:`
  .dataspeak-panel {
    top: auto !important;
    bottom: 0 !important;
    left: 0 !important;
    right: 0 !important;
    width: 100vw !important;
    max-width: 100vw !important;
    height: min(85dvh, var(--ds-panel-h)) !important;
    max-height: 85dvh !important;
    border-radius: var(--ds-radius-panel) var(--ds-radius-panel) 0 0 !important;
  }
  .dataspeak-footer { padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px)); }`}
  .dataspeak-launcher, .dataspeak-teaser {
    margin-bottom: env(safe-area-inset-bottom, 0px);
  }${i.hide_on_mobile?`
  .dataspeak-container { display: none !important; }`:``}
}`}function ur(){let e=e=>`background-color: var(${e}); background-image: linear-gradient(140deg, color-mix(in srgb, var(${e}) 82%, #ffffff) 0%, var(${e}) 50%, color-mix(in srgb, var(${e}) 78%, #000000) 100%);`;return`
.dataspeak-voice-modal {
  position: absolute;
  inset: 0;
  z-index: 20;
  display: flex;
  flex-direction: column;
  background: var(--ds-bg);
  color: var(--ds-bot-text);
  border-radius: inherit;
  overflow: hidden;
  --ds-state: var(--ds-bot-text);
}
.dataspeak-voice-modal[data-state="listening"] { --ds-state: #10b981; }
.dataspeak-voice-modal[data-state="speaking"],
.dataspeak-voice-modal[data-state="thinking"] { --ds-state: var(--ds-primary); }
.dataspeak-voice-modal[data-state="muted"] { --ds-state: #f59e0b; }
.dataspeak-voice-modal[data-state="error"] { --ds-state: #ef4444; }

.dataspeak-voice-head { gap: 12px; }
.dataspeak-voice-title { font-weight: var(--ds-heading-weight); font-size: calc(var(--ds-font-size) + 1px); }
.dataspeak-voice-timer { font-variant-numeric: tabular-nums; font-size: calc(var(--ds-font-size) - 1px); opacity: 0.85; }

.dataspeak-voice-error {
  margin: 12px 16px 0;
  padding: 8px 12px;
  border-radius: min(12px, var(--ds-radius-bubble));
  font-size: calc(var(--ds-font-size) - 1px);
  background: color-mix(in srgb, #ef4444 12%, var(--ds-bg));
  color: color-mix(in srgb, #ef4444 75%, var(--ds-bot-text));
  border: 1px solid color-mix(in srgb, #ef4444 35%, transparent);
}

.dataspeak-voice-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 16px 16px 0;
}
.dataspeak-voice-stage {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 6px 0 16px;
  flex-shrink: 0;
}
.dataspeak-voice-orb-wrap { position: relative; width: 88px; height: 88px; }
.dataspeak-voice-ring {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: color-mix(in srgb, var(--ds-state) 18%, transparent);
  transition: transform 90ms linear, background-color 0.2s;
}
.dataspeak-voice-orb {
  position: absolute;
  inset: 12px;
  border-radius: 50%;
  ${e(`--ds-primary`)}
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 10px 24px color-mix(in srgb, var(--ds-primary) 35%, transparent);
}
.dataspeak-voice-orb svg { width: 26px; height: 26px; }
.dataspeak-voice-modal[data-state="speaking"] .dataspeak-voice-ring { animation: ds-voice-pulse 1.3s ease-in-out infinite; }
.dataspeak-voice-modal[data-state="thinking"] .dataspeak-voice-ring { animation: ds-voice-breathe 1.6s ease-in-out infinite; }
@keyframes ds-voice-pulse { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.28); } }
@keyframes ds-voice-breathe { 0%, 100% { opacity: 0.55; } 50% { opacity: 1; } }

.dataspeak-voice-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: calc(var(--ds-font-size) - 2px);
  font-weight: 600;
  background: color-mix(in srgb, var(--ds-state) 14%, transparent);
  color: color-mix(in srgb, var(--ds-state) 72%, var(--ds-bot-text));
}
.dataspeak-voice-badge::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ds-state);
}

.dataspeak-voice-captions {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 10px;
}
.dataspeak-voice-line {
  max-width: 85%;
  padding: var(--ds-bubble-pad);
  border-radius: var(--ds-radius-bubble);
  font-size: calc(var(--ds-font-size) - 1px);
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.dataspeak-voice-line.agent { align-self: flex-start; background: var(--ds-bot-bubble); color: var(--ds-bot-text); }
.dataspeak-voice-line.user { align-self: flex-end; background: var(--ds-user-bubble); color: var(--ds-user-text); }
.dataspeak-voice-line.streaming { opacity: 0.8; }
.dataspeak-voice-sender { display: block; font-size: calc(var(--ds-font-size) - 3px); font-weight: 600; opacity: 0.7; margin-bottom: 2px; }
.dataspeak-voice-hint {
  align-self: center;
  font-size: calc(var(--ds-font-size) - 1px);
  color: color-mix(in srgb, var(--ds-bot-text) 60%, var(--ds-bg));
  padding: 8px 0;
}
.dataspeak-voice-note {
  padding: 8px 12px;
  margin-bottom: 10px;
  border-radius: min(12px, var(--ds-radius-bubble));
  font-size: calc(var(--ds-font-size) - 1px);
  background: color-mix(in srgb, #10b981 12%, var(--ds-bg));
  border: 1px solid color-mix(in srgb, #10b981 35%, transparent);
}
.dataspeak-voice-reply { display: flex; gap: 8px; padding: 8px 0 4px; }
.dataspeak-voice-input {
  flex: 1;
  min-width: 0;
  font: inherit;
  font-size: var(--ds-font-size);
  padding: 9px 12px;
  border-radius: min(14px, var(--ds-radius-bubble));
  border: 1px solid var(--ds-border);
  background: var(--ds-input-bg);
  color: var(--ds-bot-text);
}
.dataspeak-voice-input:focus { outline: 2px solid color-mix(in srgb, var(--ds-primary) 45%, transparent); outline-offset: 1px; }

.dataspeak-voice-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 18px;
  flex-wrap: wrap;
  padding: 14px 16px calc(18px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--ds-border);
  flex-shrink: 0;
}
.dataspeak-voice-round {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  border: 1px solid var(--ds-border);
  background: color-mix(in srgb, var(--ds-bot-text) 6%, var(--ds-bg));
  color: var(--ds-bot-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s, transform 0.15s;
}
.dataspeak-voice-round:hover { background: color-mix(in srgb, var(--ds-bot-text) 12%, var(--ds-bg)); }
.dataspeak-voice-round.active {
  background: color-mix(in srgb, #f59e0b 18%, var(--ds-bg));
  color: color-mix(in srgb, #f59e0b 70%, var(--ds-bot-text));
  border-color: color-mix(in srgb, #f59e0b 45%, transparent);
}
.dataspeak-voice-round.hangup {
  width: 60px;
  height: 60px;
  border: none;
  background: #ef4444;
  color: #ffffff;
  box-shadow: 0 8px 20px rgba(239, 68, 68, 0.35);
}
.dataspeak-voice-round.hangup:hover { background: #dc2626; transform: translateY(-1px); }
.dataspeak-voice-round.hangup svg { width: 24px; height: 24px; }
.dataspeak-voice-btn {
  font: inherit;
  font-size: calc(var(--ds-font-size) - 1px);
  font-weight: 600;
  padding: 10px 18px;
  border-radius: 999px;
  border: 1px solid var(--ds-border);
  background: transparent;
  color: var(--ds-bot-text);
  cursor: pointer;
}
.dataspeak-voice-btn:hover { background: color-mix(in srgb, var(--ds-bot-text) 8%, transparent); }
.dataspeak-voice-btn.primary { ${e(`--ds-primary`)} color: #ffffff; border-color: transparent; }
.dataspeak-voice-btn.primary:hover { filter: brightness(1.06); }
.dataspeak-voice-round:focus-visible,
.dataspeak-voice-btn:focus-visible { outline: 3px solid color-mix(in srgb, var(--ds-primary) 45%, transparent); outline-offset: 2px; }

.dataspeak-sr {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

@media (prefers-reduced-motion: reduce) {
  .dataspeak-voice-ring { transition: none; animation: none !important; transform: none !important; }
  .dataspeak-voice-round.hangup:hover { transform: none; }
}`}function dr(e=le(),t={}){let n=e.shape.position===`bottom-left`,r=n?`bottom: var(--ds-offset-y); left: var(--ds-offset-x);`:`bottom: var(--ds-offset-y); right: var(--ds-offset-x);`,i=n?`bottom: calc(var(--ds-offset-y) + var(--ds-launcher-size) + 12px); left: var(--ds-offset-x);`:`bottom: calc(var(--ds-offset-y) + var(--ds-launcher-size) + 12px); right: var(--ds-offset-x);`,a=e=>`color-mix(in srgb, var(--ds-primary) ${e}%, transparent)`,o=e=>`color-mix(in srgb, var(${e}) 82%, #ffffff)`,s=e=>`color-mix(in srgb, var(${e}) 78%, #000000)`;return ir(e)+`
:host {
  all: initial;
  position: fixed;
  visibility: visible !important;
  z-index: 2147483647;
  font-family: var(--ds-font);
  font-size: var(--ds-font-size);
  line-height: 1.5;
  letter-spacing: normal;
  text-align: left;
  color: var(--ds-bot-text);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.dataspeak-container {
  visibility: visible !important;
}

.dataspeak-container.dataspeak-hidden {
  display: none !important;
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
  width: var(--ds-launcher-size);
  height: var(--ds-launcher-size);
  border-radius: var(--ds-launcher-radius);
  background-color: var(--ds-launcher-bg);
  background-image: linear-gradient(140deg, ${o(`--ds-launcher-bg`)} 0%, var(--ds-launcher-bg) 45%, ${s(`--ds-launcher-bg`)} 100%);
  color: var(--ds-launcher-icon);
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

.dataspeak-launcher-label {
  display: none;
}

.dataspeak-launcher-logo {
  width: 62%;
  height: 62%;
  object-fit: contain;
  border-radius: 6px;
}

.dataspeak-launcher svg {
  width: calc(var(--ds-launcher-size) * 0.45);
  height: calc(var(--ds-launcher-size) * 0.45);
  fill: currentColor;
  transition: transform 0.25s ease;
}

.dataspeak-panel {
  position: fixed;
  ${i}
  width: var(--ds-panel-w);
  max-width: calc(100vw - 32px);
  height: var(--ds-panel-h);
  max-height: calc(100dvh - var(--ds-offset-y) - var(--ds-launcher-size) - 24px);
  background: var(--ds-bg);
  border-radius: var(--ds-radius-panel);
  box-shadow: var(--ds-panel-shadow);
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

${lr(e,!!t.preview,r)}

.dataspeak-teaser {
  position: fixed;
  ${i}
  max-width: min(280px, calc(100vw - 2 * var(--ds-offset-x)));
  display: flex;
  align-items: flex-start;
  gap: 4px;
  background: var(--ds-bg);
  color: var(--ds-bot-text);
  border: 1px solid var(--ds-border);
  border-radius: var(--ds-radius-bubble);
  box-shadow: 0 14px 36px rgba(15, 23, 42, 0.18), 0 2px 6px rgba(15, 23, 42, 0.08);
  z-index: 2147483646;
  transform-origin: ${n?`bottom left`:`bottom right`};
  animation: dataspeak-teaser-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) both;
}

@keyframes dataspeak-teaser-in {
  from { opacity: 0; transform: translateY(10px) scale(0.96); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

.dataspeak-teaser-body {
  font: inherit;
  font-size: var(--ds-font-size);
  line-height: 1.45;
  text-align: left;
  color: inherit;
  background: transparent;
  border: none;
  cursor: pointer;
  padding: 12px 0 12px 14px;
  flex: 1;
  min-width: 0;
  word-break: break-word;
}

.dataspeak-teaser-body:focus-visible,
.dataspeak-teaser-close:focus-visible {
  outline: 2px solid var(--ds-primary);
  outline-offset: 2px;
  border-radius: 6px;
}

.dataspeak-teaser-close {
  background: transparent;
  border: none;
  color: inherit;
  opacity: 0.55;
  cursor: pointer;
  width: 26px;
  height: 26px;
  margin: 6px 6px 0 0;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.dataspeak-teaser-close:hover { opacity: 0.9; background: color-mix(in srgb, var(--ds-bot-text) 8%, transparent); }

@media (prefers-reduced-motion: reduce) {
  .dataspeak-teaser { animation: none; }
}

.dataspeak-header {
  position: relative;
  padding: 16px 14px 16px 16px;
  background-color: var(--ds-header-bg);
  background-image:
    radial-gradient(120% 160% at 100% 0%, rgba(255, 255, 255, 0.24), rgba(255, 255, 255, 0) 55%),
    linear-gradient(135deg, ${o(`--ds-header-bg`)} 0%, var(--ds-header-bg) 50%, ${s(`--ds-header-bg`)} 100%);
  color: var(--ds-header-text);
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
  overflow: hidden;
}

.dataspeak-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.dataspeak-avatar img.contain {
  object-fit: contain;
  padding: 5px;
  background: #ffffff;
}

.dataspeak-header-title {
  font-weight: var(--ds-heading-weight);
  font-size: calc(var(--ds-font-size) + 1.5px);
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
  color: var(--ds-header-text);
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
  padding: var(--ds-msg-pad);
  display: flex;
  flex-direction: column;
  gap: var(--ds-msg-gap);
  background-color: var(--ds-bg);
  background-color: color-mix(in srgb, var(--ds-bg) 96%, var(--ds-bot-text) 4%);
  background-image: linear-gradient(180deg, ${a(7)} 0%, transparent 140px);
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
  padding: var(--ds-bubble-pad);
  font-size: var(--ds-font-size);
  line-height: 1.55;
  word-break: break-word;
}

.dataspeak-msg-row.user .dataspeak-bubble {
  background-color: var(--ds-user-bubble);
  background-image: linear-gradient(135deg, ${o(`--ds-user-bubble`)} 0%, var(--ds-user-bubble) 55%, ${s(`--ds-user-bubble`)} 100%);
  color: var(--ds-user-text);
  border-radius: var(--ds-radius-bubble) var(--ds-radius-bubble) min(6px, var(--ds-radius-bubble)) var(--ds-radius-bubble);
  box-shadow: 0 6px 16px color-mix(in srgb, var(--ds-user-bubble) 26%, transparent);
}

.dataspeak-msg-row.assistant .dataspeak-bubble {
  background-color: var(--ds-bot-bubble);
  color: var(--ds-bot-text);
  border: 1px solid var(--ds-border);
  border-radius: var(--ds-radius-bubble) var(--ds-radius-bubble) var(--ds-radius-bubble) min(6px, var(--ds-radius-bubble));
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
  background: color-mix(in srgb, var(--ds-primary) 9%, var(--ds-bg));
  color: #3730a3;
  color: color-mix(in srgb, var(--ds-primary) 70%, var(--ds-bot-text));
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
  background: var(--ds-bot-bubble);
  border: 1px solid var(--ds-border);
  border-radius: var(--ds-radius-bubble) var(--ds-radius-bubble) var(--ds-radius-bubble) min(6px, var(--ds-radius-bubble));
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 6px 16px rgba(15, 23, 42, 0.05);
  width: fit-content;
}

.dataspeak-dot {
  width: 7px;
  height: 7px;
  border-radius: 4px;
  background-color: var(--ds-primary);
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
  background: var(--ds-bg);
  border-top: 1px solid var(--ds-border);
  flex-shrink: 0;
}

.dataspeak-input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.dataspeak-input {
  flex: 1;
  border: 1px solid var(--ds-border);
  border-radius: min(14px, calc(var(--ds-radius-bubble) + 2px));
  padding: 10px 14px;
  font-size: var(--ds-font-size);
  line-height: 1.4;
  outline: none;
  resize: none;
  max-height: 104px;
  min-height: 42px;
  color: var(--ds-bot-text);
  background: var(--ds-input-bg);
  font-family: inherit;
  transition: border-color 0.15s, background-color 0.15s, box-shadow 0.15s;
}

.dataspeak-input::placeholder {
  color: color-mix(in srgb, var(--ds-bot-text) 45%, transparent);
}

.dataspeak-input:focus {
  border-color: var(--ds-primary);
  background: var(--ds-input-bg);
  box-shadow: 0 0 0 3px ${a(16)};
}

.dataspeak-send-btn {
  width: 42px;
  height: 42px;
  border-radius: min(14px, calc(var(--ds-radius-bubble) + 2px));
  background-color: var(--ds-primary);
  background-image: linear-gradient(140deg, ${o(`--ds-primary`)} 0%, var(--ds-primary) 50%, ${s(`--ds-primary`)} 100%);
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
  color: color-mix(in srgb, var(--ds-bot-text) 45%, transparent);
  margin-top: 8px;
}

.dataspeak-branding a {
  color: color-mix(in srgb, var(--ds-bot-text) 65%, transparent);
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
  background: color-mix(in srgb, currentColor 10%, transparent);
  padding: 2px 4px;
  border-radius: 3px;
  font-family: monospace;
  font-size: 12px;
}
.dataspeak-msg-row.assistant .dataspeak-bubble a {
  color: var(--ds-primary);
}
.dataspeak-bubble a {
  color: inherit;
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

.dataspeak-starters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}

.dataspeak-chip {
  font: inherit;
  font-size: calc(var(--ds-font-size) - 1px);
  line-height: 1.3;
  text-align: left;
  padding: 7px 12px;
  border-radius: 999px;
  border: 1px solid ${a(35)};
  background: color-mix(in srgb, var(--ds-primary) 8%, var(--ds-bg));
  color: color-mix(in srgb, var(--ds-primary) 75%, var(--ds-bot-text));
  cursor: pointer;
  transition: background-color 0.15s, border-color 0.15s;
}

.dataspeak-chip:hover {
  background: color-mix(in srgb, var(--ds-primary) 16%, var(--ds-bg));
  border-color: var(--ds-primary);
}

.dataspeak-chip:focus-visible {
  outline: 2px solid var(--ds-primary);
  outline-offset: 2px;
}
`+ur()+ar(e)+or(e)+sr(e)}function ei(e=le(),t={}){let n=!!t.preview,r=document.createElement(`div`);r.id=`dataspeak-chatbot-widget-root`,r.style.setProperty(`display`,`block`,`important`),r.style.setProperty(`visibility`,`visible`,`important`),r.style.setProperty(`position`,`fixed`,`important`),r.style.setProperty(`z-index`,`2147483647`,`important`),r.style.setProperty(`border`,`none`,`important`),r.style.setProperty(`margin`,`0`,`important`),r.style.setProperty(`padding`,`0`,`important`),r.style.setProperty(`width`,`0`,`important`),r.style.setProperty(`height`,`0`,`important`),r.style.setProperty(`overflow`,`visible`,`important`);let i=r.attachShadow({mode:`open`}),a;if(`adoptedStyleSheets`in i&&typeof CSSStyleSheet<`u`&&`replaceSync`in CSSStyleSheet.prototype){let e=new CSSStyleSheet;i.adoptedStyleSheets=[e],a=t=>e.replaceSync(t)}else{let e=document.createElement(`style`);i.appendChild(e),a=t=>{e.textContent=t}}let o=e=>{st(e.typography.font),a(dr(e,{preview:n}))};o(e);let s=document.createElement(`div`);return s.id=`dataspeak-widget-app`,i.appendChild(s),document.body.appendChild(r),{host:r,shadowRoot:i,mountContainer:s,updateStyles:o}}function ti(e,t){if(!e)return!1;let n=t||`/`,r=RegExp(`^`+e.split(`*`).map(e=>e.replace(/[.+?^${}()|[\]\\]/g,`\\$&`)).join(`.*`)+`$`);return r.test(n)?!0:n.length>1&&n.endsWith(`/`)&&r.test(n.slice(0,-1))}function ni(e,t){if(!e||e.mode===`all`||e.paths.length===0)return!0;let n=e.paths.some(e=>ti(e,t));return e.mode===`only`?n:!n}var ri,J,ii,ai=Object.is,oi=0,si=[],ci=[],Y=t,li=Y.__r,ui=Y.diffed,di=Y.__c,ea=Y.unmount;function ta(e){var t=ri++;Y.__h&&Y.__h(J,t,oi||e),oi=0;var n=J.__H||(J.__H={__:[],__h:[]});return n.__[t]||(n.__[t]={})}function X(e){return oi=1,na(eo,e)}function na(e,t,n){var r,i=ta(2);return i.t=e,i.__c||(i.__=[n?n(t):eo(void 0,t),function(e){var t=(i.__N||i.__)[0],n=i.t(t,e);ai(t,n)||(i.__N=[n,i.__[1]],i.__c.setState({}))}],i.__c=J,J.__f||(J.__f=!0,J.shouldComponentUpdate=(r=J.shouldComponentUpdate,function(e,t,n){var i=this.__H;if(!i)return!0;var a=!1,o=this.props!=e;if(i.__.some(function(e){e.__N&&(a=!0,ai(e.__[0],e.__N[0])||(o=!0))}),r){var s=r.call(this,e,t,n);return a?s||o:s}return!a||o}))),i.__}function Z(e,t){var n=ta(3);!Y.__s&&da(n.__H,t)&&(n.__P=!0,n.__=e,n.u=t,J.__H.__h.push(n))}function Q(e){return oi=5,ra(function(){return{current:e}},[])}function ra(e,t){var n=ta(7);return da(n.__H,t)&&(n.__=e(),n.__H=t),n.__}function ia(e){for(var t,n=[],r=function(){try{la(t)}catch(r){e?Y.__e(r,{__:(t=t.__P)&&t.__v}):(t.__c=function(){throw r},n.push(t))}};t=ci.shift();)r();ci=n}function aa(){var e;do for(ia(1);e=si.shift();){var t=e.__H;if(e.__P&&t)try{t.__h.some(la),t.__h.some(ua),t.__h=[]}catch(n){t.__h=[],Y.__e(n,e.__v)}}while(ci.length)}Y.__k=ia,Y.__r=function(e){li&&li(e);var t=e.__c,n=t.__H;n&&(J==t?t.__h=[]:(n.__h.some(la),n.__h.some(ua)),n.__h=[],n.__.some(function(e){e.__N&&(e.__=e.__N),e.u=e.__N=void 0})),J=t,ri=0},Y.diffed=function(e){ui&&ui(e);var t=e.__c;t&&t.__H&&(t.__H.__h.length&&ca(si.push(t)),t.__H.__.some(function(e){e.u&&(e.__H=e.u)})),J=null},Y.__c=function(e,t){t.some(function(e){try{e.__h.some(la),e.__h=e.__h.filter(function(e){return!e.__||ua(e)})}catch(t){e.__h=[function(){throw t}]}}),di&&di(e,t)},Y.unmount=function(e){ea&&ea(e);var t,n,r=e.__c;r&&r.__H&&(r.__H.__.some(function(r){try{if(r.__P&&r.__c){if(n===void 0){for(n=e.__;n&&(!n.__c||!n.__c.__P);)n=n.__;n&&=n.__c}r.__P=n,ca(ci.push(r))}else la(r)}catch(e){t=e}}),r.__H=void 0,t&&Y.__e(t,r.__v))};var oa=typeof requestAnimationFrame==`function`;function sa(e){var t=function(){clearTimeout(n),oa&&cancelAnimationFrame(r),setTimeout(e)},n=setTimeout(t,35),r=oa&&requestAnimationFrame(t)}function ca(e){e!=1&&ii==Y.requestAnimationFrame||((ii=Y.requestAnimationFrame)||sa)(aa)}function la(e){var t=e.__c;typeof t==`function`&&(e.__c=void 0,t())}function ua(e){e.__c=e.__()}function da(e,t){return!e||e.length!=t.length||t.some(function(t,n){return!ai(t,e[n])})}function eo(e,t){return typeof t==`function`?t(e):t}function to(e){try{let t=new URL(e,`https://dummy-base-domain.internal`);return t.protocol===`http:`||t.protocol===`https:`}catch{return!1}}function no(e){let t=[],n=e,r=0;for(;n.length>0;){let e=n.match(/^\[([^\]]+)\]\(([^)]+)\)/);if(e){let i=e[1],a=e[2].trim();to(a)?t.push(y(`a`,{key:`lnk-${r++}`,href:a,target:`_blank`,rel:`noopener noreferrer`},i)):t.push(i),n=n.slice(e[0].length);continue}let i=n.match(/^(\*\*|__)(.*?)\1/);if(i&&i[2]){t.push(y(`strong`,{key:`b-${r++}`},no(i[2]))),n=n.slice(i[0].length);continue}let a=n.match(/^`([^`]+)`/);if(a&&a[1]){t.push(y(`code`,{key:`code-${r++}`},a[1])),n=n.slice(a[0].length);continue}let o=n.match(/^(\*|_)(.*?)\1/);if(o&&o[2]){t.push(y(`em`,{key:`em-${r++}`},no(o[2]))),n=n.slice(o[0].length);continue}let s=n.match(/^\[Source:\s*([^\]]+)\]/);if(s&&s[1]){t.push(y(`span`,{key:`cit-${r++}`,class:`dataspeak-source-badge`},`📄 ${s[1]}`)),n=n.slice(s[0].length);continue}let c=n.search(/(\[|\*\*|__|`|\*|_)/);if(c===-1){t.push(n);break}c===0?(t.push(n[0]),n=n.slice(1)):(t.push(n.slice(0,c)),n=n.slice(c))}return t}function ro({content:e}){if(!e)return y(`span`,null,``);let t=e.split(`
`),n=[],r=[],i=0;for(let e=0;e<t.length;e++){let a=t[e],o=a.trim(),s=o.match(/^[-*]\s+(.*)$/);s?r.push(y(`li`,{key:`li-${i}-${r.length}`},no(s[1]))):(r.length>0&&(n.push(y(`ul`,{key:`ul-${i++}`},r)),r=[]),o.length!==0&&n.push(y(`p`,{key:`p-${i++}`},no(a))))}return r.length>0&&n.push(y(`ul`,{key:`ul-${i++}`},r)),y(`div`,{class:`dataspeak-markdown-body`},n)}function io(e,t,n=24e3){if(t<=0||n<=0)return new ArrayBuffer(0);let r=t/n,i=Math.max(1,Math.floor(e.length/r)),a=new ArrayBuffer(i*2),o=new DataView(a);for(let t=0;t<i;t++){let n=Math.floor(t*r),i=Math.min(e.length,Math.floor((t+1)*r)),a=0,s=0;for(let t=n;t<i;t++)a+=e[t],s++;let c=s>0?a/s:e[n]||0,l=Math.max(-1,Math.min(1,c));o.setInt16(t*2,l<0?l*32768:l*32767,!0)}return a}function ao(e){if(!e.length)return 0;let t=0;for(let n=0;n<e.length;n++)t+=e[n]*e[n];return Math.sqrt(t/e.length)}function oo(e){let{status:t,isMuted:n,isAgentSpeaking:r,agentState:i}=e;return t===`connecting`?`Connecting...`:t===`mic_error`?`Microphone blocked`:t===`error`?`Connection error`:t===`ended`?`Call ended`:t===`escalated`?`Human support`:r?`Speaking`:i===`searching`?`Searching...`:i===`thinking`?`Thinking...`:n?`Muted`:`Listening`}var so=`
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
`;function co({apiBase:e,sessionToken:t,initialEscalationId:n=null,onEscalationChange:r,onClose:i}){let[a,o]=X(n?`escalated`:`connecting`),[s,c]=X(`idle`),[l,u]=X(!1),[d,f]=X(0),[p,m]=X([]),[h,g]=X(``),_=Q(null),[v,b]=X(0),[x,S]=X(!1),[C,w]=X(null),[T,ee]=X(n),[E,D]=X([]),[O,k]=X(``),[A,te]=X(0),j=Q(null),M=Q(null),ne=Q(null),N=Q(null),re=Q(null),P=Q(0),F=Q([]),ie=Q(0),I=Q(!1),L=Q(24e3),R=Q(a),ae=Q(!1);Z(()=>{I.current=l},[l]),Z(()=>{R.current=a},[a]),Z(()=>{let e=_.current;e&&(e.scrollTop=e.scrollHeight)},[p,h,E]),Z(()=>{if(a!==`connected`)return;let e=setInterval(()=>{b(e=>e+1)},1e3);return()=>clearInterval(e)},[a]);let z=()=>{for(let e of F.current)try{e.stop()}catch{}F.current=[],S(!1),M.current&&(P.current=M.current.currentTime)},oe=e=>{let t=M.current;if(!t||e.byteLength<2)return;let n=new DataView(e),r=Math.floor(e.byteLength/2),i=L.current||24e3,a=t.createBuffer(1,r,i),o=a.getChannelData(0);for(let e=0;e<r;e++)o[e]=n.getInt16(e*2,!0)/32768;let s=t.createBufferSource();s.buffer=a,s.connect(t.destination);let l=F.current.length===0?.025:0,u=Math.max(t.currentTime+l,P.current);s.start(u),P.current=u+a.duration,F.current.push(s),S(!0),c(`idle`),s.onended=()=>{F.current=F.current.filter(e=>e!==s),F.current.length===0&&S(!1)}},B=()=>{if(z(),N.current){try{N.current.port.onmessage=null,N.current.disconnect()}catch{}N.current=null}re.current&&=(re.current.disconnect(),null),ne.current&&=(ne.current.getTracks().forEach(e=>e.stop()),null),M.current&&=(M.current.close().catch(()=>{}),null),f(0)};Z(()=>{if(n)return;let i=!1;ae.current=!1,o(`connecting`),c(`idle`),w(null),b(0),g(``);let a=e.replace(/\/$/,``).replace(/^https:\/\//i,`wss://`).replace(/^http:\/\//i,`ws://`),s=new WebSocket(`${a}/api/voice/web/ws?token=${encodeURIComponent(t)}`);s.binaryType=`arraybuffer`,j.current=s;let l=(e,t)=>{if(i||I.current||s.readyState!==WebSocket.OPEN){f(0);return}let n=ao(e);f(Math.min(1,n*6)),F.current.length>0&&n>=.08?(ie.current+=1,ie.current>=2&&(ie.current=0,z(),s.send(JSON.stringify({type:`barge_in`})))):ie.current=0;let r=io(e,t,L.current||24e3);s.send(r)};return(async()=>{try{if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia)throw Error(`Microphone API unavailable`);let e=new(window.AudioContext||window.webkitAudioContext);if(e.state===`suspended`&&await e.resume(),i){e.close().catch(()=>{});return}M.current=e;let t=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:!0,noiseSuppression:!0,autoGainControl:!0}});if(i){t.getTracks().forEach(e=>e.stop());return}ne.current=t;let n=e.createMediaStreamSource(lo(t)),r=!1;if(e.audioWorklet&&typeof Blob<`u`&&typeof URL<`u`)try{let t=new Blob([so],{type:`application/javascript`}),a=URL.createObjectURL(t);try{await e.audioWorklet.addModule(a)}finally{URL.revokeObjectURL(a)}if(!i){let t=new AudioWorkletNode(e,`dataspeak-pcm-capture`);t.port.onmessage=t=>{t.data instanceof Float32Array&&l(t.data,e.sampleRate)},n.connect(t),t.connect(e.destination),N.current=t,r=!0}}catch{r=!1}if(!r&&!i){let t=e.createScriptProcessor(2048,1,1);re.current=t,t.onaudioprocess=t=>{l(t.inputBuffer.getChannelData(0),e.sampleRate)},n.connect(t),t.connect(e.destination)}}catch{if(i)return;o(`mic_error`),w(`Microphone permission denied or unavailable.`),B();try{(s.readyState===WebSocket.OPEN||s.readyState===WebSocket.CONNECTING)&&s.close(1e3,`Microphone unavailable`)}catch{}}})(),s.onopen=()=>{i||R.current},s.onmessage=e=>{if(!i){if(typeof e.data==`string`)try{let t=JSON.parse(e.data);if(t.type===`session_status`)t.status===`connecting`&&R.current!==`mic_error`&&o(`connecting`);else if(t.type===`session_ready`)t.sample_rate&&(L.current=Number(t.sample_rate)||24e3),R.current!==`mic_error`&&o(`connected`);else if(t.type===`agent_state`)(t.state===`searching`||t.state===`thinking`||t.state===`idle`)&&c(t.state);else if(t.type===`clear_audio`)z(),g(``);else if(t.type===`transcript_delta`&&t.text&&t.role!==`user`)c(`idle`),g(e=>e+String(t.text));else if(t.type===`transcript_final`&&t.text)(t.role||`assistant`)!==`user`&&(g(``),c(`idle`)),m(e=>[...e.slice(-12),{id:`c-${Date.now()}-${Math.random()}`,role:t.role||`assistant`,text:t.text}]);else if(t.type===`turn_complete`)g(``),c(`idle`);else if(t.type===`escalation_started`&&t.escalation_id){let e=Number(t.escalation_id);ee(e),r?.(e),o(`escalated`),g(``),c(`idle`),B()}else t.type===`error`&&(w(t.message||`Voice service error`),c(`idle`),t.code===`provider_unavailable`&&o(`error`))}catch{}else e.data instanceof ArrayBuffer&&oe(e.data)}},s.onerror=()=>{!i&&R.current!==`mic_error`&&(o(`error`),w(`Unable to connect to voice support.`))},s.onclose=e=>{B(),i||R.current!==`mic_error`&&R.current!==`escalated`&&(!ae.current&&(e.reason||e.code&&e.code!==1e3&&e.code!==1005)&&w(t=>t||e.reason||`Call disconnected (code ${e.code}).`),o(e=>e===`escalated`||e===`mic_error`?e:`ended`))},()=>{i=!0;try{s.readyState===WebSocket.OPEN&&s.send(JSON.stringify({type:`stop`})),s.close()}catch{}B()}},[e,t,n,A]),Z(()=>{if(!T)return;let n=!0,r=e.replace(/\/$/,``),i=async()=>{try{let e=await fetch(`${r}/api/voice/widget/escalations/${T}/messages`,{headers:{Authorization:`Bearer ${t}`}});if(e.ok&&n){let t=await e.json();D(t)}}catch{}};i();let a=setInterval(i,2e3);return()=>{n=!1,clearInterval(a)}},[e,t,T]);let V=()=>{ae.current=!0,j.current&&j.current.readyState===WebSocket.OPEN&&(j.current.send(JSON.stringify({type:`stop`})),j.current.close()),B(),T&&r?.(null),i()},se=()=>{m([]),te(e=>e+1)},ce=async()=>{let n=O.trim();if(!n||!T)return;k(``);let r=e.replace(/\/$/,``),i=await fetch(`${r}/api/voice/widget/escalations/${T}/messages`,{method:`POST`,headers:{"Content-Type":`application/json`,Authorization:`Bearer ${t}`},body:JSON.stringify({content:n})});if(i.ok){let e=await i.json();D(t=>[...t,e])}},le=`${String(Math.floor(v/60)).padStart(2,`0`)}:${String(v%60).padStart(2,`0`)}`,ue=oo({status:a,isMuted:l,isAgentSpeaking:x,agentState:s}),H=a===`mic_error`||a===`error`?`error`:x?`speaking`:s===`idle`?l?`muted`:a===`connected`?`listening`:`idle`:`thinking`,de=a===`connecting`||a===`connected`,U=a===`mic_error`||a===`ended`||a===`error`,W=a===`connected`&&!l?1+Math.min(d,1)*.35:1,G=e=>y(`svg`,{viewBox:`0 0 24 24`,width:20,height:20,fill:`none`,stroke:`currentColor`,"stroke-width":2,"stroke-linecap":`round`,"stroke-linejoin":`round`,"aria-hidden":`true`},y(`path`,{d:e})),K=`M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3`,q=`M2 2l20 20M9 9v3a3 3 0 0 0 5.1 2.1M15 9.3V5a3 3 0 0 0-5.9-.7M17 16.9A7 7 0 0 1 5 12v-2m14 0v2c0 .8-.1 1.5-.4 2.2M12 19v3`;return y(`div`,{class:`dataspeak-voice-modal`,"data-state":H},[y(`div`,{class:`dataspeak-header dataspeak-voice-head`},[y(`div`,{class:`dataspeak-voice-title`},a===`escalated`?`Human support`:`Voice support`),y(`span`,{class:`dataspeak-voice-timer`},le)]),C&&y(`div`,{class:`dataspeak-voice-error`,role:`alert`},C),a===`escalated`?y(`div`,{class:`dataspeak-voice-body`},[y(`div`,{class:`dataspeak-voice-note`},`Connected to a support specialist. Replies appear here automatically.`),y(`div`,{class:`dataspeak-voice-captions`,ref:_},E.map(e=>y(`div`,{key:e.id,class:`dataspeak-voice-line ${e.sender_role===`visitor`?`user`:`agent`}`},[e.sender_role!==`visitor`&&y(`span`,{class:`dataspeak-voice-sender`},e.sender_role===`agent`?`Support`:`System`),e.content_masked]))),y(`div`,{class:`dataspeak-voice-reply`},[y(`input`,{type:`text`,class:`dataspeak-voice-input`,value:O,onInput:e=>k(e.target.value),onKeyDown:e=>{e.key===`Enter`&&ce()},placeholder:`Message support…`,"aria-label":`Message support`}),y(`button`,{class:`dataspeak-voice-btn primary`,onClick:ce},`Send`)])]):y(`div`,{class:`dataspeak-voice-body`},[y(`div`,{class:`dataspeak-voice-stage`},[y(`div`,{class:`dataspeak-voice-orb-wrap`},[y(`div`,{class:`dataspeak-voice-ring`,style:`transform:scale(${W.toFixed(3)});`}),y(`div`,{class:`dataspeak-voice-orb`},G(l?q:K))]),y(`span`,{class:`dataspeak-voice-badge`,"data-testid":`voice-activity-badge`,"aria-live":`polite`},ue)]),y(`div`,{class:`dataspeak-voice-captions`,ref:_},[a===`connecting`&&p.length===0&&y(`div`,{class:`dataspeak-voice-hint`},`Connecting to the voice assistant…`),...p.map(e=>y(`div`,{key:e.id,class:`dataspeak-voice-line ${e.role===`user`?`user`:`agent`}`},[y(`span`,{class:`dataspeak-sr`},e.role===`user`?`You: `:`Assistant: `),e.text])),h&&y(`div`,{key:`streaming-agent`,class:`dataspeak-voice-line agent streaming`},[y(`span`,{class:`dataspeak-sr`},`Assistant: `),h])])]),y(`div`,{class:`dataspeak-voice-actions`},[de&&y(`button`,{class:`dataspeak-voice-round ${l?`active`:``}`,onClick:()=>u(e=>!e),"aria-pressed":l?`true`:`false`,"aria-label":l?`Unmute microphone`:`Mute microphone`,title:l?`Unmute`:`Mute`},G(l?q:K)),U&&y(`button`,{class:`dataspeak-voice-btn primary`,onClick:se},a===`mic_error`?`Retry microphone`:`Call again`),U?y(`button`,{class:`dataspeak-voice-btn`,onClick:V,"aria-label":`Hang up call`},`Back to chat`):y(`button`,{class:`dataspeak-voice-round hangup`,onClick:V,"aria-label":`Hang up call`,title:T?`End chat`:`Hang up`},G(`M10.7 13.3a16 16 0 0 0 3.4 2.6l1.3-1.3a2 2 0 0 1 2.1-.4c.8.3 1.7.5 2.6.6a2 2 0 0 1 1.7 2v3a2 2 0 0 1-2.2 2A19.8 19.8 0 0 1 3 5.2 2 2 0 0 1 5 3h3a2 2 0 0 1 2 1.7c.1.9.3 1.8.6 2.6a2 2 0 0 1-.4 2.1L8.9 10.7M22 2 2 22`))])])}function lo(e){return e}function uo({text:e,onOpen:t,onDismiss:n}){return y(`div`,{class:`dataspeak-teaser`,role:`status`,"aria-live":`polite`},[y(`button`,{type:`button`,class:`dataspeak-teaser-body`,onClick:t},e),y(`button`,{type:`button`,class:`dataspeak-teaser-close`,onClick:n,"aria-label":`Dismiss message`},y(`svg`,{viewBox:`0 0 24 24`,width:`14`,height:`14`,fill:`none`,stroke:`currentColor`,"stroke-width":`2.2`},y(`path`,{d:`M18 6L6 18M6 6l12 12`})))])}var es=864e5;function ts(e){return`dataspeak_teaser_${e}`}function ns(e,t,n=Date.now()){if(t===`always`)return!0;try{if(t===`session`)return window.sessionStorage.getItem(ts(e))===null;let r=Number(window.localStorage.getItem(ts(e)));return!Number.isFinite(r)||r<=0||n-r>=es}catch{return!0}}function rs(e,t,n=Date.now()){if(t!==`always`)try{(t===`session`?window.sessionStorage:window.localStorage).setItem(ts(e),String(n))}catch{}}var is=null;function as(){if(is)return is;let e=window,t=e.AudioContext||e.webkitAudioContext;if(!t)return null;try{is=new t}catch{is=null}return is}function os(){try{let e=as();if(!e)return;let t=()=>{let t=e.currentTime+.01;[880,1318.5].forEach((n,r)=>{let i=e.createOscillator(),a=e.createGain(),o=t+r*.12;i.type=`sine`,i.frequency.setValueAtTime(n,o),a.gain.setValueAtTime(1e-4,o),a.gain.exponentialRampToValueAtTime(.08,o+.02),a.gain.exponentialRampToValueAtTime(1e-4,o+.35),i.connect(a).connect(e.destination),i.start(o),i.stop(o+.4)})};e.state===`suspended`?e.resume().then(t).catch(()=>void 0):t()}catch{}}var ss={chat:[`M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z`],sparkle:[`M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z`,`M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z`],help:[`M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z`,`M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3`,`M12 17h.01`],headset:[`M3 18v-6a9 9 0 0 1 18 0v6`,`M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z`]};function cs(e){return y(`svg`,{viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`,"stroke-linecap":`round`,"stroke-linejoin":`round`},ss[e].map(e=>y(`path`,{d:e})))}function ls(e){let t=new Set,n=[];for(let r of e||[]){if(!r)continue;let e=`${(r.document_name||``).trim().toLowerCase()}::${r.page_number??``}`;t.has(e)||(t.add(e),n.push(r))}return n}function us({initialConfig:e,configReady:t=!1,hiddenOnPage:n=!1,preview:r=!1,teaserPreviewNonce:i=0}){let[a,o]=X(!1),[s,c]=X(!1),[l,u]=X([]),[d,f]=X(e),[p,m]=X(null),[h,g]=X([]),[_,v]=X(``),[b,x]=X(!1),[S,C]=X(null),[w,T]=X(null),[ee,E]=X(null),[D,O]=X(!1),[k,A]=X(null),[te,j]=X(!1),[M,ne]=X(()=>{try{let t=sessionStorage.getItem(`ds_voice_esc_${e.publicKey}`);return t?Number(t):null}catch{return null}}),N=Q(null),re=Q(null),P=Q(null),F=Q(null);Z(()=>()=>{F.current?.abort()},[]),Z(()=>{let e=nn(d.publicKey);e&&m(e);let t=d.greetingMessage||`Hello! How can I help you today?`;g([{id:`msg-greeting`,role:`assistant`,text:t}])},[d.publicKey]),Z(()=>{f(e),g(t=>t.length===1&&t[0].id===`msg-greeting`?[{...t[0],text:e.greetingMessage||`Hello! How can I help you today?`}]:t)},[e]),Z(()=>{let e=setInterval(async()=>{if(p&&on(p))try{let e=await cn(d.apiBase,d.publicKey,p);m(e)}catch{}},3e5);return()=>clearInterval(e)},[d.apiBase,d.publicKey,p]),Z(()=>{let e=N.current?.parentElement;e&&(typeof e.scrollTo==`function`?e.scrollTo({top:e.scrollHeight,behavior:`smooth`}):e.scrollTop=e.scrollHeight)},[h,b]);let ie=e=>{ne(e);try{let t=`ds_voice_esc_${d.publicKey}`;e?sessionStorage.setItem(t,String(e)):sessionStorage.removeItem(t)}catch{}},I=Q(null),L=Q(p);L.current=p,Z(()=>{let e=`${d.apiBase}|${d.publicKey}`;if(I.current===e&&(!a||L.current!==null))return;I.current=e;let t=!0;return(async()=>{try{let e=await cn(d.apiBase,d.publicKey,L.current);if(!t)return;m(e);let n=await fetch(`${d.apiBase.replace(/\/$/,``)}/api/voice/widget/config`,{headers:{Authorization:`Bearer ${e.sessionToken}`}});if(n.ok&&t){let e=await n.json();O(!!(e.voice_enabled&&e.web_voice_enabled)),A(e.greeting_text||null)}}catch{}})(),()=>{t=!1}},[a,d.apiBase,d.publicKey]);let R=Q(!1),ae=Q(!1),z=Q(!1);z.current=a,a&&(ae.current=!0);let oe=(d.appearance??le(d.themeColor)).behavior,B=Q(oe.sound);B.current=oe.sound;let V=oe.teaser;Z(()=>{if(r||!t||n||!V.enabled||a||ae.current||!ns(d.publicKey,V.frequency))return;let e=window.setTimeout(()=>{z.current||ae.current||(rs(d.publicKey,V.frequency),c(!0),B.current&&os())},V.delay_seconds*1e3);return()=>window.clearTimeout(e)},[r,t,n,V.enabled,V.delay_seconds,V.frequency,d.publicKey,a]),Z(()=>{i>0&&(o(!1),c(!0))},[i]),Z(()=>{a&&c(!1)},[a]),Z(()=>{n&&(o(!1),c(!1))},[n]),Z(()=>{if(a)setTimeout(()=>re.current?.focus(),150);else if(R.current){let e=P.current?.getRootNode();document.hasFocus()&&e&&`activeElement`in e&&e.activeElement&&P.current?.focus()}R.current=a},[a]),Z(()=>{let e=e=>{e.key===`Escape`&&a&&o(!1)};return window.addEventListener(`keydown`,e),()=>window.removeEventListener(`keydown`,e)},[a]),Z(()=>{if(w===null||w<=0)return;let e=setTimeout(()=>{T(e=>e&&e>1?e-1:null)},1e3);return()=>clearTimeout(e)},[w]);let se=()=>{o(!a),C(null)},ce=()=>{F.current&&=(F.current.abort(),null),x(!1),g(e=>e.map((t,n)=>n===e.length-1&&t.role===`assistant`?{...t,isStreaming:!1,text:t.text?t.text+`

*(Generation stopped)*`:`*(Generation cancelled)*`}:t))},ue=async()=>{F.current&&=(F.current.abort(),null),x(!1),an(d.publicKey),m(null),g([{id:`msg-greeting-${Date.now()}`,role:`assistant`,text:d.greetingMessage||`Hello! How can I help you today?`}]),C(null)},H=async e=>{let t=(typeof e==`string`?e:_).trim();if(!t||b||w!==null)return;v(``),C(null),E(t);let n=`user-${Date.now()}`,r=`asst-${Date.now()}`;g(e=>[...e,{id:n,role:`user`,text:t},{id:r,role:`assistant`,text:``,isStreaming:!0}]),x(!0);let i=new AbortController;F.current=i;try{let e=await cn(d.apiBase,d.publicKey,p);m(e),await tr(d.apiBase,e.sessionToken,t,e.conversationId,e=>{g(t=>t.map(t=>t.id===r?{...t,text:t.text+e}:t))},e=>{F.current=null,x(!1),E(null),B.current&&(!z.current||document.hidden)&&os(),g(t=>t.map(t=>t.id===r?{...t,text:typeof e.replacedAnswer==`string`?e.replacedAnswer:t.text,isStreaming:!1,sources:e.sources}:t))},(e,t)=>{F.current=null,x(!1),C(e),t&&T(t),g(e=>e.filter(e=>!(e.id===r&&!e.text)).map(e=>e.id===r?{...e,isStreaming:!1}:e))},i.signal)}catch(e){F.current=null,x(!1),e.name!==`AbortError`&&!i.signal.aborted&&C(e.message||`Unable to establish secure connection`),g(e=>e.filter(e=>!(e.id===r&&!e.text)).map(e=>e.id===r?{...e,isStreaming:!1}:e))}},de=e=>{e.key===`Enter`&&!e.shiftKey&&(e.preventDefault(),H())},U=d.appearance??le(d.themeColor),W=e=>e&&!l.includes(e)?e:null,G=e=>()=>u(t=>t.includes(e)?t:[...t,e]),K=W(ct(U.branding.logo_url,d.apiBase)),q=U.branding.avatar.kind===`image`?W(ct(U.branding.avatar.url,d.apiBase)):U.branding.avatar.kind===`logo`?K:null,et=U.shape.launcher_icon,tt=U.branding.starter_questions.length>0&&!h.some(e=>e.role===`user`)&&!b;return y(`div`,{class:`dataspeak-container${n?` dataspeak-hidden`:``}`},[s&&!a&&!n?y(uo,{text:V.text||d.greetingMessage||`Hello! How can I help you today?`,onOpen:()=>{c(!1),o(!0),C(null)},onDismiss:()=>c(!1)}):null,y(`button`,{ref:P,class:`dataspeak-launcher`,onClick:se,"aria-label":a?`Close chat assistant`:`Open chat assistant`,"aria-expanded":a},a?y(`svg`,{viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M18 6L6 18M6 6l12 12`})):[et===`logo`&&K?y(`img`,{class:`dataspeak-launcher-logo`,src:K,alt:``,onError:G(K)}):cs(et===`logo`?`chat`:et),U.shape.launcher_shape===`pill`&&U.shape.launcher_label?y(`span`,{class:`dataspeak-launcher-label`},U.shape.launcher_label):null]),y(`div`,{class:`dataspeak-panel ${a?`open`:``}`,role:`dialog`,"aria-modal":`true`,"aria-label":d.widgetTitle||`AI Assistant`,"aria-hidden":a?`false`:`true`},[te&&p&&y(co,{apiBase:d.apiBase,sessionToken:p.sessionToken,greetingText:k,initialEscalationId:M,onEscalationChange:ie,onClose:()=>j(!1)}),y(`div`,{class:`dataspeak-header`},[y(`div`,{class:`dataspeak-header-left`},[y(`div`,{class:`dataspeak-avatar`,"aria-hidden":`true`},q?y(`img`,{src:q,alt:``,onError:G(q),class:U.branding.avatar.kind===`logo`?`contain`:void 0}):U.branding.avatar.initials||`AI`),y(`div`,null,[y(`div`,{class:`dataspeak-header-title`},d.widgetTitle||`AI Assistant`),U.branding.subtitle?y(`div`,{class:`dataspeak-header-status`},[y(`span`,{class:`dataspeak-status-dot`}),U.branding.subtitle]):null])]),y(`div`,{class:`dataspeak-header-actions`},[(D||M)&&y(`button`,{class:`dataspeak-icon-btn`,onClick:()=>j(!0),title:`Call Support`,"aria-label":`Call Support`},y(`svg`,{width:`18`,height:`18`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z`}))),y(`button`,{class:`dataspeak-icon-btn`,onClick:ue,title:`Start new chat`,"aria-label":`Start new chat`},y(`svg`,{width:`18`,height:`18`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8M21 3v5h-5M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16M3 21v-5h5`}))),y(`button`,{class:`dataspeak-icon-btn`,onClick:()=>o(!1),title:`Close chat`,"aria-label":`Close chat`},y(`svg`,{width:`18`,height:`18`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2`},y(`path`,{d:`M18 6L6 18M6 6l12 12`})))])]),y(`div`,{class:`dataspeak-messages`,"aria-live":`polite`},[...h.filter(e=>!(b&&e.role===`assistant`&&!e.text)).map(e=>y(`div`,{key:e.id,class:`dataspeak-msg-row ${e.role}`},[y(`div`,{class:`dataspeak-bubble`},e.role===`assistant`?y(ro,{content:e.text}):e.text),e.sources&&e.sources.length>0?y(`div`,{class:`dataspeak-sources`},ls(e.sources).map((e,t)=>y(`span`,{key:`src-${t}`,class:`dataspeak-source-badge ${e.grounding_status===`unverified`?`unverified`:``}`,title:e.grounding_status===`unverified`?`Evidence unverified`:void 0},`${e.grounding_status===`unverified`?`⚠️`:`📄`} ${e.document_name}${e.page_number?` (p. ${e.page_number})`:``}`))):null])),b&&h[h.length-1]?.text===``?y(`div`,{class:`dataspeak-typing`,"aria-label":`Assistant is thinking`},[y(`span`,{class:`dataspeak-dot`}),y(`span`,{class:`dataspeak-dot`}),y(`span`,{class:`dataspeak-dot`})]):null,tt?y(`div`,{class:`dataspeak-starters`},U.branding.starter_questions.map(e=>y(`button`,{type:`button`,class:`dataspeak-chip`,onClick:()=>H(e)},e))):null,y(`div`,{ref:N})]),S?y(`div`,{class:`dataspeak-error-banner`},[y(`span`,null,S),w===null?ee?y(`button`,{class:`dataspeak-retry-btn`,onClick:()=>{let e=ee;C(null),e&&(v(e),setTimeout(()=>{re.current?.focus()},50))},"aria-label":`Retry previous message`},`Retry`):null:y(`span`,{class:`dataspeak-countdown`},` (${w}s)`)]):null,y(`div`,{class:`dataspeak-footer`},[y(`div`,{class:`dataspeak-input-row`},[y(`textarea`,{ref:re,class:`dataspeak-input`,placeholder:w===null?U.branding.input_placeholder||`Type a message...`:`Rate limit active... wait ${w}s`,value:_,disabled:w!==null,rows:1,onInput:e=>v(e.target.value),onKeyDown:de}),b?y(`button`,{class:`dataspeak-stop-btn`,onClick:ce,"aria-label":`Stop generation`,title:`Stop generation`},y(`svg`,{width:`14`,height:`14`,viewBox:`0 0 24 24`,fill:`currentColor`},y(`rect`,{x:`4`,y:`4`,width:`16`,height:`16`,rx:`2`}))):y(`button`,{class:`dataspeak-send-btn`,onClick:H,disabled:!_.trim()||w!==null,"aria-label":`Send message`},y(`svg`,{width:`16`,height:`16`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,"stroke-width":`2.5`},y(`path`,{d:`M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z`})))]),U.branding.show_branding?y(`div`,{class:`dataspeak-branding`},[`Powered by `,y(`a`,{href:`https://www.dataspeak.live/?utm_source=widget&utm_medium=powered_by`,target:`_blank`,rel:`noopener noreferrer`},`DataSpeakAI`)]):null])])])}var $=document.currentScript||null;function ds(){let e={},t=``,n=window.location.origin,r=`#3b82f6`,i=`AI Assistant`,a=`Hello! How can I help you today?`,o=`bottom-right`;if($){t=$.getAttribute(`data-key`)||``;let s=$.src;if(s)try{n=new URL(s).origin}catch{}let c=$.getAttribute(`data-api`);c&&(n=c),$.getAttribute(`data-theme`)&&(r=$.getAttribute(`data-theme`),e.themeColor=r),$.getAttribute(`data-title`)&&(i=$.getAttribute(`data-title`),e.widgetTitle=i),$.getAttribute(`data-position`)&&(o=$.getAttribute(`data-position`),e.position=o),$.getAttribute(`data-welcome`)&&(a=$.getAttribute(`data-welcome`),e.greetingMessage=a)}return{config:{publicKey:t,apiBase:n,themeColor:r,widgetTitle:i,greetingMessage:a,position:o},explicit:e}}function ec(e){let{config:t,explicit:n}=ds(),r={...t,...e},i={...n,...e};if(!r.publicKey){console.warn(`[DataSpeakAI] Missing data-key on widget script. Widget initialization aborted.`);return}let a=dt($?.getAttribute(`data-preview-session`));if(a&&en(r.publicKey,a),document.getElementById(`dataspeak-chatbot-widget-root`))return;let o=!!a,s=ln(r,{},i),c=ei(s.appearance,{preview:o}),l={},u=!1,d=0,f=s,p=()=>o||ni(f.appearance?.behavior.page_rules,window.location.pathname),m=()=>{I(y(us,{initialConfig:f,configReady:u,hiddenOnPage:!p(),preview:o,teaserPreviewNonce:d}),c.mountContainer)},h=()=>{f=ln(r,l,i),f.appearance&&c.updateStyles(f.appearance),m()};if(m(),!o){let e=window.location.pathname,t=p(),n=()=>{let n=window.location.pathname,r=p();(n!==e||r!==t)&&(e=n,t=r,m())};window.addEventListener(`popstate`,n),window.addEventListener(`hashchange`,n),window.setInterval(n,1e3)}return o&&window.addEventListener(`message`,e=>{if(e.source!==window.parent)return;let t=e.data;if(!t)return;if(t.action===`teaser-preview`){d+=1,m();return}if(t.action!==`appearance`)return;let n={...l,appearance:et(t.appearance)};typeof t.widgetTitle==`string`&&(n.widgetTitle=t.widgetTitle.slice(0,80)),typeof t.greetingMessage==`string`&&(n.greetingMessage=t.greetingMessage.slice(0,500)),l=n,h()}),un(r.apiBase,r.publicKey).then(e=>{l={...e,...l},u=!0,h()}).catch(()=>{}),c}return typeof window<`u`&&(document.readyState===`loading`?document.addEventListener(`DOMContentLoaded`,()=>ec()):ec(),window.DataSpeakAI={init:ec,version:`1.0.0`}),e.initWidget=ec,e})({});