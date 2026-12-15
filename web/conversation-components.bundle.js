var xr=globalThis,_r=xr.ShadowRoot&&(xr.ShadyCSS===void 0||xr.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,oi=Symbol(),ko=new WeakMap,Pt=class{constructor(e,t,o){if(this._$cssResult$=!0,o!==oi)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,t=this.t;if(_r&&e===void 0){let o=t!==void 0&&t.length===1;o&&(e=ko.get(t)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),o&&ko.set(t,e))}return e}toString(){return this.cssText}},wo=r=>new Pt(typeof r=="string"?r:r+"",void 0,oi),P=(r,...e)=>{let t=r.length===1?r[0]:e.reduce((o,i,s)=>o+(a=>{if(a._$cssResult$===!0)return a.cssText;if(typeof a=="number")return a;throw Error("Value passed to 'css' function must be a 'css' function result: "+a+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+r[s+1],r[0]);return new Pt(t,r,oi)},Ao=(r,e)=>{if(_r)r.adoptedStyleSheets=e.map(t=>t instanceof CSSStyleSheet?t:t.styleSheet);else for(let t of e){let o=document.createElement("style"),i=xr.litNonce;i!==void 0&&o.setAttribute("nonce",i),o.textContent=t.cssText,r.appendChild(o)}},ni=_r?r=>r:r=>r instanceof CSSStyleSheet?(e=>{let t="";for(let o of e.cssRules)t+=o.cssText;return wo(t)})(r):r;var{is:Ns,defineProperty:Bs,getOwnPropertyDescriptor:Fs,getOwnPropertyNames:Us,getOwnPropertySymbols:Hs,getPrototypeOf:js}=Object,vr=globalThis,So=vr.trustedTypes,Ws=So?So.emptyScript:"",Gs=vr.reactiveElementPolyfillSupport,It=(r,e)=>r,Ot={toAttribute(r,e){switch(e){case Boolean:r=r?Ws:null;break;case Object:case Array:r=r==null?r:JSON.stringify(r)}return r},fromAttribute(r,e){let t=r;switch(e){case Boolean:t=r!==null;break;case Number:t=r===null?null:Number(r);break;case Object:case Array:try{t=JSON.parse(r)}catch{t=null}}return t}},yr=(r,e)=>!Ns(r,e),Eo={attribute:!0,type:String,converter:Ot,reflect:!1,useDefault:!1,hasChanged:yr};Symbol.metadata??=Symbol("metadata"),vr.litPropertyMetadata??=new WeakMap;var ze=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=Eo){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let o=Symbol(),i=this.getPropertyDescriptor(e,o,t);i!==void 0&&Bs(this.prototype,e,i)}}static getPropertyDescriptor(e,t,o){let{get:i,set:s}=Fs(this.prototype,e)??{get(){return this[t]},set(a){this[t]=a}};return{get:i,set(a){let c=i?.call(this);s?.call(this,a),this.requestUpdate(e,c,o)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??Eo}static _$Ei(){if(this.hasOwnProperty(It("elementProperties")))return;let e=js(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(It("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(It("properties"))){let t=this.properties,o=[...Us(t),...Hs(t)];for(let i of o)this.createProperty(i,t[i])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[o,i]of t)this.elementProperties.set(o,i)}this._$Eh=new Map;for(let[t,o]of this.elementProperties){let i=this._$Eu(t,o);i!==void 0&&this._$Eh.set(i,t)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let o=new Set(e.flat(1/0).reverse());for(let i of o)t.unshift(ni(i))}else e!==void 0&&t.push(ni(e));return t}static _$Eu(e,t){let o=t.attribute;return o===!1?void 0:typeof o=="string"?o:typeof e=="string"?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let o of t.keys())this.hasOwnProperty(o)&&(e.set(o,this[o]),delete this[o]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Ao(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,o){this._$AK(e,o)}_$ET(e,t){let o=this.constructor.elementProperties.get(e),i=this.constructor._$Eu(e,o);if(i!==void 0&&o.reflect===!0){let s=(o.converter?.toAttribute!==void 0?o.converter:Ot).toAttribute(t,o.type);this._$Em=e,s==null?this.removeAttribute(i):this.setAttribute(i,s),this._$Em=null}}_$AK(e,t){let o=this.constructor,i=o._$Eh.get(e);if(i!==void 0&&this._$Em!==i){let s=o.getPropertyOptions(i),a=typeof s.converter=="function"?{fromAttribute:s.converter}:s.converter?.fromAttribute!==void 0?s.converter:Ot;this._$Em=i;let c=a.fromAttribute(t,s.type);this[i]=c??this._$Ej?.get(i)??c,this._$Em=null}}requestUpdate(e,t,o,i=!1,s){if(e!==void 0){let a=this.constructor;if(i===!1&&(s=this[e]),o??=a.getPropertyOptions(e),!((o.hasChanged??yr)(s,t)||o.useDefault&&o.reflect&&s===this._$Ej?.get(e)&&!this.hasAttribute(a._$Eu(e,o))))return;this.C(e,t,o)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(e,t,{useDefault:o,reflect:i,wrapped:s},a){o&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,a??t??this[e]),s!==!0||a!==void 0)||(this._$AL.has(e)||(this.hasUpdated||o||(t=void 0),this._$AL.set(e,t)),i===!0&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(t){Promise.reject(t)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,s]of this._$Ep)this[i]=s;this._$Ep=void 0}let o=this.constructor.elementProperties;if(o.size>0)for(let[i,s]of o){let{wrapped:a}=s,c=this[i];a!==!0||this._$AL.has(i)||c===void 0||this.C(i,void 0,s,c)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(o=>o.hostUpdate?.()),this.update(t)):this._$EM()}catch(o){throw e=!1,this._$EM(),o}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(t=>t.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(t=>this._$ET(t,this[t])),this._$EM()}updated(e){}firstUpdated(e){}};ze.elementStyles=[],ze.shadowRootOptions={mode:"open"},ze[It("elementProperties")]=new Map,ze[It("finalized")]=new Map,Gs?.({ReactiveElement:ze}),(vr.reactiveElementVersions??=[]).push("2.1.2");var hi=globalThis,To=r=>r,kr=hi.trustedTypes,Co=kr?kr.createPolicy("lit-html",{createHTML:r=>r}):void 0,Po="$lit$",He=`lit$${Math.random().toFixed(9).slice(2)}$`,Io="?"+He,Vs=`<${Io}>`,it=document,Mt=()=>it.createComment(""),Nt=r=>r===null||typeof r!="object"&&typeof r!="function",di=Array.isArray,Zs=r=>di(r)||typeof r?.[Symbol.iterator]=="function",si=`[ 	
\f\r]`,Dt=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,qo=/-->/g,$o=/>/g,tt=RegExp(`>|${si}(?:([^\\s"'>=/]+)(${si}*=${si}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Lo=/'/g,Ro=/"/g,Oo=/^(?:script|style|textarea|title)$/i,fi=r=>(e,...t)=>({_$litType$:r,strings:e,values:t}),y=fi(1),je=fi(2),Nc=fi(3),ot=Symbol.for("lit-noChange"),S=Symbol.for("lit-nothing"),zo=new WeakMap,rt=it.createTreeWalker(it,129);function Do(r,e){if(!di(r)||!r.hasOwnProperty("raw"))throw Error("invalid template strings array");return Co!==void 0?Co.createHTML(e):e}var Ys=(r,e)=>{let t=r.length-1,o=[],i,s=e===2?"<svg>":e===3?"<math>":"",a=Dt;for(let c=0;c<t;c++){let l=r[c],f,h,b=-1,_=0;for(;_<l.length&&(a.lastIndex=_,h=a.exec(l),h!==null);)_=a.lastIndex,a===Dt?h[1]==="!--"?a=qo:h[1]!==void 0?a=$o:h[2]!==void 0?(Oo.test(h[2])&&(i=RegExp("</"+h[2],"g")),a=tt):h[3]!==void 0&&(a=tt):a===tt?h[0]===">"?(a=i??Dt,b=-1):h[1]===void 0?b=-2:(b=a.lastIndex-h[2].length,f=h[1],a=h[3]===void 0?tt:h[3]==='"'?Ro:Lo):a===Ro||a===Lo?a=tt:a===qo||a===$o?a=Dt:(a=tt,i=void 0);let x=a===tt&&r[c+1].startsWith("/>")?" ":"";s+=a===Dt?l+Vs:b>=0?(o.push(f),l.slice(0,b)+Po+l.slice(b)+He+x):l+He+(b===-2?c:x)}return[Do(r,s+(r[t]||"<?>")+(e===2?"</svg>":e===3?"</math>":"")),o]},Bt=class r{constructor({strings:e,_$litType$:t},o){let i;this.parts=[];let s=0,a=0,c=e.length-1,l=this.parts,[f,h]=Ys(e,t);if(this.el=r.createElement(f,o),rt.currentNode=this.el.content,t===2||t===3){let b=this.el.content.firstChild;b.replaceWith(...b.childNodes)}for(;(i=rt.nextNode())!==null&&l.length<c;){if(i.nodeType===1){if(i.hasAttributes())for(let b of i.getAttributeNames())if(b.endsWith(Po)){let _=h[a++],x=i.getAttribute(b).split(He),T=/([.?@])?(.*)/.exec(_);l.push({type:1,index:s,name:T[2],strings:x,ctor:T[1]==="."?li:T[1]==="?"?ci:T[1]==="@"?ui:yt}),i.removeAttribute(b)}else b.startsWith(He)&&(l.push({type:6,index:s}),i.removeAttribute(b));if(Oo.test(i.tagName)){let b=i.textContent.split(He),_=b.length-1;if(_>0){i.textContent=kr?kr.emptyScript:"";for(let x=0;x<_;x++)i.append(b[x],Mt()),rt.nextNode(),l.push({type:2,index:++s});i.append(b[_],Mt())}}}else if(i.nodeType===8)if(i.data===Io)l.push({type:2,index:s});else{let b=-1;for(;(b=i.data.indexOf(He,b+1))!==-1;)l.push({type:7,index:s}),b+=He.length-1}s++}}static createElement(e,t){let o=it.createElement("template");return o.innerHTML=e,o}};function vt(r,e,t=r,o){if(e===ot)return e;let i=o!==void 0?t._$Co?.[o]:t._$Cl,s=Nt(e)?void 0:e._$litDirective$;return i?.constructor!==s&&(i?._$AO?.(!1),s===void 0?i=void 0:(i=new s(r),i._$AT(r,t,o)),o!==void 0?(t._$Co??=[])[o]=i:t._$Cl=i),i!==void 0&&(e=vt(r,i._$AS(r,e.values),i,o)),e}var ai=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:o}=this._$AD,i=(e?.creationScope??it).importNode(t,!0);rt.currentNode=i;let s=rt.nextNode(),a=0,c=0,l=o[0];for(;l!==void 0;){if(a===l.index){let f;l.type===2?f=new Ft(s,s.nextSibling,this,e):l.type===1?f=new l.ctor(s,l.name,l.strings,this,e):l.type===6&&(f=new pi(s,this,e)),this._$AV.push(f),l=o[++c]}a!==l?.index&&(s=rt.nextNode(),a++)}return rt.currentNode=it,i}p(e){let t=0;for(let o of this._$AV)o!==void 0&&(o.strings!==void 0?(o._$AI(e,o,t),t+=o.strings.length-2):o._$AI(e[t])),t++}},Ft=class r{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,o,i){this.type=2,this._$AH=S,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=o,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=vt(this,e,t),Nt(e)?e===S||e==null||e===""?(this._$AH!==S&&this._$AR(),this._$AH=S):e!==this._$AH&&e!==ot&&this._(e):e._$litType$!==void 0?this.$(e):e.nodeType!==void 0?this.T(e):Zs(e)?this.k(e):this._(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==S&&Nt(this._$AH)?this._$AA.nextSibling.data=e:this.T(it.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:o}=e,i=typeof o=="number"?this._$AC(e):(o.el===void 0&&(o.el=Bt.createElement(Do(o.h,o.h[0]),this.options)),o);if(this._$AH?._$AD===i)this._$AH.p(t);else{let s=new ai(i,this),a=s.u(this.options);s.p(t),this.T(a),this._$AH=s}}_$AC(e){let t=zo.get(e.strings);return t===void 0&&zo.set(e.strings,t=new Bt(e)),t}k(e){di(this._$AH)||(this._$AH=[],this._$AR());let t=this._$AH,o,i=0;for(let s of e)i===t.length?t.push(o=new r(this.O(Mt()),this.O(Mt()),this,this.options)):o=t[i],o._$AI(s),i++;i<t.length&&(this._$AR(o&&o._$AB.nextSibling,i),t.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let o=To(e).nextSibling;To(e).remove(),e=o}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},yt=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,o,i,s){this.type=1,this._$AH=S,this._$AN=void 0,this.element=e,this.name=t,this._$AM=i,this.options=s,o.length>2||o[0]!==""||o[1]!==""?(this._$AH=Array(o.length-1).fill(new String),this.strings=o):this._$AH=S}_$AI(e,t=this,o,i){let s=this.strings,a=!1;if(s===void 0)e=vt(this,e,t,0),a=!Nt(e)||e!==this._$AH&&e!==ot,a&&(this._$AH=e);else{let c=e,l,f;for(e=s[0],l=0;l<s.length-1;l++)f=vt(this,c[o+l],t,l),f===ot&&(f=this._$AH[l]),a||=!Nt(f)||f!==this._$AH[l],f===S?e=S:e!==S&&(e+=(f??"")+s[l+1]),this._$AH[l]=f}a&&!i&&this.j(e)}j(e){e===S?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??"")}},li=class extends yt{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===S?void 0:e}},ci=class extends yt{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==S)}},ui=class extends yt{constructor(e,t,o,i,s){super(e,t,o,i,s),this.type=5}_$AI(e,t=this){if((e=vt(this,e,t,0)??S)===ot)return;let o=this._$AH,i=e===S&&o!==S||e.capture!==o.capture||e.once!==o.once||e.passive!==o.passive,s=e!==S&&(o===S||i);i&&this.element.removeEventListener(this.name,this,o),s&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},pi=class{constructor(e,t,o){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=o}get _$AU(){return this._$AM._$AU}_$AI(e){vt(this,e)}};var Ks=hi.litHtmlPolyfillSupport;Ks?.(Bt,Ft),(hi.litHtmlVersions??=[]).push("3.3.3");var Mo=(r,e,t)=>{let o=t?.renderBefore??e,i=o._$litPart$;if(i===void 0){let s=t?.renderBefore??null;o._$litPart$=i=new Ft(e.insertBefore(Mt(),s),s,void 0,t??{})}return i._$AI(r),i};var gi=globalThis,R=class extends ze{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Mo(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return ot}};R._$litElement$=!0,R.finalized=!0,gi.litElementHydrateSupport?.({LitElement:R});var Xs=gi.litElementPolyfillSupport;Xs?.({LitElement:R});(gi.litElementVersions??=[]).push("4.2.2");var Qs={attribute:!0,type:String,converter:Ot,reflect:!1,hasChanged:yr},Js=(r=Qs,e,t)=>{let{kind:o,metadata:i}=t,s=globalThis.litPropertyMetadata.get(i);if(s===void 0&&globalThis.litPropertyMetadata.set(i,s=new Map),o==="setter"&&((r=Object.create(r)).wrapped=!0),s.set(t.name,r),o==="accessor"){let{name:a}=t;return{set(c){let l=e.get.call(this);e.set.call(this,c),this.requestUpdate(a,l,r,!0,c)},init(c){return c!==void 0&&this.C(a,void 0,r,c),c}}}if(o==="setter"){let{name:a}=t;return function(c){let l=this[a];e.call(this,c),this.requestUpdate(a,l,r,!0,c)}}throw Error("Unsupported decorator location: "+o)};function m(r){return(e,t)=>typeof t=="object"?Js(r,e,t):((o,i,s)=>{let a=i.hasOwnProperty(s);return i.constructor.createProperty(s,o),a?Object.getOwnPropertyDescriptor(i,s):void 0})(r,e,t)}function pe(r){return m({...r,state:!0,attribute:!1})}var nt=(r,e,t)=>(t.configurable=!0,t.enumerable=!0,Reflect.decorate&&typeof e!="object"&&Object.defineProperty(r,e,t),t);function kt(r,e){return(t,o,i)=>{let s=a=>a.renderRoot?.querySelector(r)??null;if(e){let{get:a,set:c}=typeof o=="object"?t:i??(()=>{let l=Symbol();return{get(){return this[l]},set(f){this[l]=f}}})();return nt(t,o,{get(){let l=a.call(this);return l===void 0&&(l=s(this),(l!==null||this.hasUpdated)&&c.call(this,l)),l}})}return nt(t,o,{get(){return s(this)}})}}function D(r,e,t){return new CustomEvent(r,{bubbles:!0,composed:!0,detail:e,...t})}var ea={"actionCopy.label":"Copy message","actionCopy.copied":"Copied","actionEdit.triggerLabel":"Edit message","actionEdit.textareaLabel":"Edit message","actionEdit.submitLabel":"Save & Submit","actionEdit.cancelLabel":"Cancel","actionEdit.editingBadge":"Editing\u2026","actionFeedback.positiveLabel":"Good response","actionFeedback.negativeLabel":"Bad response","messageActions.toolbarLabel":"Message actions","messageActions.regenerate":"Regenerate response","chatComposer.placeholder":"Type a message...","chatComposer.sendLabel":"Send message","chatComposer.stopLabel":"Stop generation","promptInput.placeholder":"Type a message...","messageItem.showMore":"Show more","messageItem.showLess":"Show less","messageItem.errorText":"Failed to generate response","messageItem.retryLabel":"Retry","messageItem.userAvatar":"You","generationControls.toolbarLabel":"Generation controls","generationControls.stop":"Stop","generationControls.stopLabel":"Stop generation","generationControls.pause":"Pause","generationControls.pauseLabel":"Pause generation","generationControls.resume":"Resume","generationControls.resumeLabel":"Resume generation","typingIndicator.ariaLabel":"AI is typing","typingIndicator.thinkingMessage":"Thinking\u2026","typingIndicator.workingMessage":"Working\u2026","templatePicker.heading":"Choose a template","templatePicker.closeLabel":"Close","templatePicker.searchPlaceholder":"Search templates...","templatePicker.searchLabel":"Search templates","templatePicker.emptyText":"No templates match your search.","modelSelector.placeholder":"Select model...","modelSelector.searchPlaceholder":"Search models...","modelSelector.searchLabel":"Search models","modelSelector.emptyText":"No models found","attachmentChip.pending":"Waiting\u2026","attachmentChip.connecting":"Connecting\u2026","attachmentChip.error":"Error","attachmentChip.uploadError":"Upload error","attachmentChip.retryLabel":"Retry upload {filename}","attachmentChip.removeLabel":"Remove {filename}","attachmentPanel.triggerLabel":"Add files","attachmentPanel.dropOverlay":"Drop files here","messageAttachments.removeLabel":"Remove {filename}","messageAttachments.moreCount":"+{count} more","suggestionChips.ariaLabel":"Suggestions","suggestionChips.moreCount":"+{count} more","nudgeBanner.dismissLabel":"Dismiss","dropdownSelect.placeholder":"Select...","dropdownSelect.searchPlaceholder":"Search...","filterBar.ariaLabel":"Filters","filterBar.excludeLabel":"Exclude:","filterBar.excludePlaceholder":"Topics to avoid...","modeSelector.ariaLabel":"Chat mode","modeSelector.selectLabel":"Select mode","parameterPanel.showAdvanced":"Show advanced","parameterPanel.hideAdvanced":"Hide advanced","dropZone.label":"Drop files to upload","welcomeScreen.heading":"How can I help you?","caveatNotice.message":"AI can make mistakes. Check important info.","chatHeader.agentName":"AI Assistant","disclosureBadge.generated":"Generated by {agent}","disclosureBadge.summarized":"Summarized by {agent}","disclosureBadge.rewrote":"Rewritten by {agent}","disclosureBadge.suggested":"Suggested by {agent}","messageAvatar.altFallback":"Avatar","messageAvatar.namedAlt":"{name} avatar","messageAvatar.aiAlt":"AI avatar","scrollAnchor.label":"Scroll to bottom","confidenceIndicator.labelDefault":"Confidence","confidenceIndicator.levelLow":"low","confidenceIndicator.levelMedium":"medium","confidenceIndicator.levelHigh":"high","uncertaintyMarker.tipUnsure":"Model is uncertain about this claim","uncertaintyMarker.tipNeedsVerification":"This statement needs verification","uncertaintyMarker.tipSpeculative":"Speculative \u2014 not directly grounded in sources","feedbackForm.groupLabel":"Rate this response","feedbackForm.reasonsGroupLabel":"Reason","feedbackForm.helpfulLabel":"Helpful","feedbackForm.notHelpfulLabel":"Not helpful","feedbackForm.sendLabel":"Send","feedbackForm.cancelLabel":"Cancel","feedbackForm.placeholderUp":"What did you like? (optional)","feedbackForm.placeholderDown":"What went wrong? (optional)","feedbackForm.thanksMessage":"Thanks \u2014 your feedback was sent.","feedbackForm.reasonAccurate":"Accurate","feedbackForm.reasonWellWritten":"Well-written","feedbackForm.reasonHelpful":"Helpful","feedbackForm.reasonInaccurate":"Inaccurate","feedbackForm.reasonOffTopic":"Off-topic","feedbackForm.reasonUnsafe":"Unsafe","feedbackForm.reasonOther":"Other","correctionInput.originalLabel":"Original","correctionInput.correctionLabel":"Correction","correctionInput.reasonLabel":"Why is this wrong?","correctionInput.reasonPlaceholder":"Brief explanation","correctionInput.correctionPlaceholder":"Provide the correct version\u2026","correctionInput.submitLabel":"Submit correction","correctionInput.cancelLabel":"Cancel","correctionInput.reasonRequiredMark":"*","disagreementMarker.title":"User disagreed with this response","disagreementMarker.markResolvedLabel":"Mark resolved","disagreementMarker.inlineLabel":"Disagreement","reasoningBlock.thinking":"Thinking\u2026","reasoningBlock.thoughtFor":"Thought for {seconds}s","reasoningBlock.thoughtForMinutes":"Thought for {minutes}m {seconds}s","reasoningBlock.tokensSuffix":"\xB7 {count} tokens","reasoningBlock.expandLabel":"Show reasoning","reasoningBlock.collapseLabel":"Hide reasoning","toolCall.statusQueued":"Queued","toolCall.statusRunning":"Running","toolCall.statusDone":"Done","toolCall.statusFailed":"Failed","toolCall.argumentsLabel":"Arguments","toolCall.resultLabel":"Result","toolCall.errorLabel":"Error","toolCall.expandLabel":"Expand tool call","toolCall.collapseLabel":"Collapse tool call","toolCallList.summaryFallback":"Used {count} tools","toolCallList.summaryFallbackOne":"Used 1 tool","toolCallList.expandLabel":"Show tool calls","toolCallList.collapseLabel":"Hide tool calls","sourceList.heading":"{count} sources","sourceList.headingOne":"1 source","sourceList.openLabel":"Open source {index}","searchInput.placeholder":"Search or ask anything...","searchInput.plainPlaceholder":"Search...","searchInput.askLabel":"Ask AI","searchInput.clearLabel":"Clear search","searchFooter.ariaLabel":"Search keyboard shortcuts","searchAnswer.title":"AI Answer","searchAnswer.generatedBy":"Generated by {model}","searchAnswer.copyLabel":"Copy","searchAnswer.regenerateLabel":"Regenerate","searchAnswer.sourcesLabel":"Cited sources","searchSources.ariaLabel":"Search sources","searchSources.searchingSources":"Searching {count} sources...","searchSources.resultsSoFar":"{count} results so far","searchSources.allLabel":"All","searchSources.errorLabel":"error","searchResults.empty":"No results found.","searchResults.unknownSource":"Unknown source","searchResults.resultCount":"{count} results","searchResults.resultCountOne":"1 result","searchDialog.heading":"Search","searchDialog.closeLabel":"Close search","searchPanel.heading":"Search results"},bi=class{constructor(){this._overrides={},this._subscribers=new Set,this._pendingNotify=!1}setLocale(e){this._overrides={...e},this._scheduleNotify()}updateLocale(e){Object.assign(this._overrides,e),this._scheduleNotify()}resetLocale(){this._overrides={},this._scheduleNotify()}getLocale(){return{...this._overrides}}term(e,t){let o=this._overrides[e]??ea[e];if(t)for(let[i,s]of Object.entries(t))o=o.replaceAll(`{${i}}`,String(s));return o}subscribe(e){this._subscribers.add(e)}unsubscribe(e){this._subscribers.delete(e)}_scheduleNotify(){this._pendingNotify||(this._pendingNotify=!0,queueMicrotask(()=>{this._pendingNotify=!1,this._subscribers.forEach(e=>{try{e.requestUpdate()}catch{}})}))}},mi=new bi;var U=class{constructor(e){this._host=e,e.addController(this)}hostConnected(){mi.subscribe(this._host),this._host.requestUpdate()}hostDisconnected(){mi.unsubscribe(this._host)}term(e,t){return mi.term(e,t)}};var ta=P`
  :host {
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }

  .container {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    overflow: hidden;
    background: var(--loquix-avatar-bg, var(--loquix-ai-color-subtle, #ede9fe));
    color: var(--loquix-avatar-color, var(--loquix-ai-color, #7c3aed));
    transition: box-shadow var(--loquix-transition-duration, 200ms)
      var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  /* Size variants */
  :host([size='sm']) .container {
    width: var(--loquix-avatar-size-sm, 24px);
    height: var(--loquix-avatar-size-sm, 24px);
    font-size: 0.625rem;
  }

  :host([size='md']) .container,
  .container {
    width: var(--loquix-avatar-size-md, 32px);
    height: var(--loquix-avatar-size-md, 32px);
    font-size: 0.75rem;
  }

  :host([size='lg']) .container {
    width: var(--loquix-avatar-size-lg, 40px);
    height: var(--loquix-avatar-size-lg, 40px);
    font-size: 0.875rem;
  }

  /* Pulsing animation for thinking / streaming */
  :host([state='thinking']) .container,
  :host([state='streaming']) .container {
    animation: loquix-pulse 1.5s ease-in-out infinite;
  }

  @keyframes loquix-pulse {
    0%,
    100% {
      box-shadow: 0 0 0 0 var(--loquix-avatar-pulse-color, rgba(124, 58, 237, 0.4));
    }
    50% {
      box-shadow: 0 0 0 6px var(--loquix-avatar-pulse-color, rgba(124, 58, 237, 0));
    }
  }

  .image {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .initials {
    font-family: var(--loquix-font-family, sans-serif);
    font-weight: 600;
    text-transform: uppercase;
    user-select: none;
    line-height: 1;
  }

  .icon {
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .icon svg {
    width: 60%;
    height: 60%;
    fill: currentColor;
  }
`,ra=Object.defineProperty,Ut=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&ra(e,t,i),i},No=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.state="idle",this.size="md",this.variant="icon"}_getInitials(){if(!this.name)return"";let e=this.name.trim().split(/\s+/);return e.length===1?e[0].charAt(0):e[0].charAt(0)+e[e.length-1].charAt(0)}_renderContent(){return this.src?y`<img
        part="image"
        class="image"
        src="${this.src}"
        alt="${this.name??this._localize.term("messageAvatar.altFallback")}"
      />`:this.name?y`<span part="initials" class="initials">${this._getInitials()}</span>`:y`
      <span class="icon">
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48
               10-10S17.52 2 12 2zm0 3c1.66 0 3 1.34 3 3s-1.34
               3-3 3-3-1.34-3-3 1.34-3 3-3zm0 14.2a7.2 7.2 0 0
               1-6-3.22c.03-1.99 4-3.08 6-3.08 1.99 0 5.97 1.09
               6 3.08a7.2 7.2 0 0 1-6 3.22z"
          />
        </svg>
      </span>
    `}render(){return y`
      <div
        part="container"
        class="container"
        role="img"
        aria-label="${this.name?this._localize.term("messageAvatar.namedAlt",{name:this.name}):this._localize.term("messageAvatar.aiAlt")}"
      >
        ${this._renderContent()}
      </div>
    `}};No.styles=[ta];var st=No;Ut([m({type:String,reflect:!0})],st.prototype,"src");Ut([m({type:String,reflect:!0})],st.prototype,"name");Ut([m({type:String,reflect:!0})],st.prototype,"state");Ut([m({type:String,reflect:!0})],st.prototype,"size");Ut([m({type:String,reflect:!0})],st.prototype,"variant");customElements.get("loquix-message-avatar")||customElements.define("loquix-message-avatar",st);var Ht,ia=P`
  :host {
    display: block;
    font-size: var(--loquix-message-font-size, 0.9375rem);
    line-height: var(--loquix-message-line-height, 1.6);
    font-family: var(--loquix-font-family, sans-serif);
    color: var(--loquix-text-color, #111827);
    word-break: break-word;
  }

  /* ── Text content ── */

  .content {
    position: relative;
  }

  /* ── Code block ── */

  .code-block {
    font-family: var(--loquix-code-font-family, 'Fira Code', 'Cascadia Code', monospace);
    font-size: var(--loquix-code-font-size, 0.875em);
    line-height: var(--loquix-code-line-height, 1.5);
    background: var(--loquix-surface-secondary-bg, #f4f4f8);
    border-radius: var(--loquix-code-border-radius, 8px);
    padding: var(--loquix-code-padding, 12px 16px);
    overflow-x: auto;
    margin: 0;
    white-space: pre;
    tab-size: 2;
  }

  .code-block code {
    font-family: inherit;
    background: none;
    padding: 0;
    border-radius: 0;
  }

  /* ── Streaming: inline last slotted element only when cursor is visible ── */

  :host([streaming][streaming-cursor]:not([streaming-cursor='none'])) ::slotted(*:last-child) {
    display: inline;
  }

  /* ── Streaming cursor variants ── */

  .streaming-cursor {
    display: inline-block;
    margin-left: 2px;
    vertical-align: text-bottom;
  }

  /* Caret: thin blinking line (|) */
  .streaming-cursor.caret {
    width: 2px;
    height: 1lh;
    background: var(--loquix-cursor-color, currentColor);
    animation: loquix-blink 1s step-end infinite;
  }

  /* Block: solid pulsing rectangle — ChatGPT-style */
  .streaming-cursor.block {
    width: 0.5em;
    height: 1lh;
    background: var(--loquix-cursor-color, currentColor);
    border-radius: 1px;
    animation: loquix-pulse 1.2s ease-in-out infinite;
  }

  @keyframes loquix-blink {
    0%,
    100% {
      opacity: 1;
    }
    50% {
      opacity: 0;
    }
  }

  @keyframes loquix-pulse {
    0%,
    100% {
      opacity: 1;
    }
    50% {
      opacity: 0.3;
    }
  }

  /* ── Accessibility: reduce motion ── */
  @media (prefers-reduced-motion: reduce) {
    .streaming-cursor {
      animation: none;
      opacity: 0.7;
    }
  }
`,oa=Object.defineProperty,jt=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&oa(e,t,i),i},wt=(Ht=class extends R{constructor(){super(...arguments),this.type="text",this.streaming=!1,this.streamingCursor="none",this.allowInlineActions=!1}render(){return this.type==="code"?this._renderCode():this._renderText()}_renderText(){return y` <div class="content" part="content"><slot></slot>${this._renderCursor()}</div> `}_renderCode(){return y`
      <pre class="code-block" part="code-block"><code>${this.code??""}</code>${this._renderCursor()}</pre>
    `}_renderCursor(){return!this.streaming||!Ht._validCursors.has(this.streamingCursor)?S:y`<span
      part="cursor"
      class="streaming-cursor ${this.streamingCursor}"
      aria-hidden="true"
    ></span>`}},Ht.styles=ia,Ht._validCursors=new Set(["caret","block"]),Ht);jt([m({reflect:!0})],wt.prototype,"type");jt([m({type:Boolean,reflect:!0})],wt.prototype,"streaming");jt([m({attribute:"streaming-cursor",reflect:!0})],wt.prototype,"streamingCursor");jt([m({type:Boolean,attribute:"allow-inline-actions",reflect:!0})],wt.prototype,"allowInlineActions");jt([m()],wt.prototype,"code");var Bo=wt;customElements.get("loquix-message-content")||customElements.define("loquix-message-content",Bo);var Wt=P`
  :host {
    display: inline-flex;
  }

  :host([disabled]) {
    pointer-events: none;
    opacity: 0.4;
  }

  .action {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: var(--loquix-action-size, 28px);
    height: var(--loquix-action-size, 28px);
    padding: 0;
    border: none;
    border-radius: var(--loquix-action-border-radius, 6px);
    background: var(--loquix-action-bg, transparent);
    color: var(--loquix-action-color, var(--loquix-text-secondary-color, #6b7280));
    cursor: pointer;
    transition:
      background var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      color var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .action:hover {
    background: var(--loquix-action-hover-bg, var(--loquix-surface-secondary-bg, #f9fafb));
    color: var(--loquix-action-hover-color, var(--loquix-text-color, #111827));
  }

  .action:focus-visible {
    outline: 2px solid var(--loquix-input-focus-color, #7c3aed);
    outline-offset: 1px;
  }

  .action svg,
  .action ::slotted(svg) {
    width: 16px;
    height: 16px;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
`,na=Object.defineProperty,xi=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&na(e,t,i),i},Fo=class extends R{constructor(){super(...arguments),this.action="",this.label="",this.disabled=!1}_handleClick(){this.action&&this.dispatchEvent(D(this.action,{}))}render(){return y`
      <button
        part="button"
        class="action"
        aria-label=${this.label}
        ?disabled=${this.disabled}
        @click=${this._handleClick}
      >
        <slot></slot>
      </button>
    `}};Fo.styles=[Wt];var Pe=Fo;xi([m()],Pe.prototype,"action");xi([m()],Pe.prototype,"label");xi([m({type:Boolean,reflect:!0})],Pe.prototype,"disabled");customElements.get("loquix-action-button")||customElements.define("loquix-action-button",Pe);var sa=P`
  :host([copied]) .action {
    color: var(--loquix-action-copied-color, #22c55e);
  }

  :host([copied]) .action:hover {
    color: var(--loquix-action-copied-color, #22c55e);
  }
`,aa=Object.defineProperty,la=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&aa(e,t,i),i},Uo=class extends Pe{constructor(){super(),this._localize=new U(this),this.copied=!1,this.action="loquix-copy"}disconnectedCallback(){super.disconnectedCallback(),clearTimeout(this._copyTimer)}_handleClick(){super._handleClick(),this.copied=!0,clearTimeout(this._copyTimer),this._copyTimer=setTimeout(()=>{this.copied=!1},2e3)}render(){return y`
      <button
        part="button"
        class="action"
        aria-label=${this.copied?this._localize.term("actionCopy.copied"):this.label||this._localize.term("actionCopy.label")}
        ?disabled=${this.disabled}
        @click=${this._handleClick}
      >
        ${this.copied?y`
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <polyline points="20 6 9 17 4 12"></polyline>
              </svg>
            `:y`
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
              </svg>
            `}
      </button>
    `}};Uo.styles=[Wt,sa];var _i=Uo;la([m({type:Boolean,reflect:!0})],_i.prototype,"copied");customElements.get("loquix-action-copy")||customElements.define("loquix-action-copy",_i);var ca=P`
  :host([active]) .action {
    color: var(--loquix-action-active-color, var(--loquix-ai-color, #7c3aed));
  }

  :host([active]) .action:hover {
    color: var(--loquix-action-active-color, var(--loquix-ai-color, #7c3aed));
  }
`,ua=Object.defineProperty,Ho=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&ua(e,t,i),i},jo=class extends Pe{constructor(){super(),this._localize=new U(this),this.sentiment="positive",this.active=!1,this.action="loquix-feedback"}_handleClick(){var e;if(this.active=!this.active,this.active){let t=this.parentElement??this.getRootNode(),o=(e=t.querySelectorAll)==null?void 0:e.call(t,"loquix-action-feedback");o?.forEach(i=>{i!==this&&i.sentiment!==this.sentiment&&(i.active=!1)})}this.dispatchEvent(D("loquix-feedback",{sentiment:this.sentiment}))}render(){let e=this.sentiment==="positive"?this._localize.term("actionFeedback.positiveLabel"):this._localize.term("actionFeedback.negativeLabel");return y`
      <button
        part="button"
        class="action"
        aria-label=${e}
        aria-pressed=${this.active}
        ?disabled=${this.disabled}
        @click=${this._handleClick}
      >
        ${this.sentiment==="positive"?y`
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path
                  d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"
                ></path>
              </svg>
            `:y`
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path
                  d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17"
                ></path>
              </svg>
            `}
      </button>
    `}};jo.styles=[Wt,ca];var wr=jo;Ho([m({reflect:!0})],wr.prototype,"sentiment");Ho([m({type:Boolean,reflect:!0})],wr.prototype,"active");customElements.get("loquix-action-feedback")||customElements.define("loquix-action-feedback",wr);var pa=P`
  :host {
    display: inline-flex;
  }

  :host([disabled]) {
    pointer-events: none;
    opacity: 0.4;
  }

  :host([editing]) {
    display: block;
    width: 100%;
  }

  /* ── Trigger button ── */

  .trigger {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: var(--loquix-action-size, 28px);
    height: var(--loquix-action-size, 28px);
    padding: 0;
    border: none;
    border-radius: var(--loquix-action-border-radius, 6px);
    background: var(--loquix-action-bg, transparent);
    color: var(
      --loquix-edit-icon-color,
      var(--loquix-action-color, var(--loquix-text-secondary-color, #6b7280))
    );
    cursor: pointer;
    transition:
      background var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      color var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .trigger:hover {
    background: var(--loquix-action-hover-bg, var(--loquix-surface-secondary-bg, #f9fafb));
    color: var(
      --loquix-edit-icon-color-hover,
      var(--loquix-action-hover-color, var(--loquix-text-color, #111827))
    );
  }

  .trigger:focus-visible {
    outline: 2px solid var(--loquix-input-focus-color, #7c3aed);
    outline-offset: 1px;
  }

  .trigger svg,
  .trigger ::slotted(svg) {
    width: var(--loquix-edit-icon-size, 16px);
    height: var(--loquix-edit-icon-size, 16px);
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }

  /* ── Inline editor ── */

  .editor {
    display: flex;
    flex-direction: column;
  }

  .textarea {
    display: block;
    width: 100%;
    min-height: var(--loquix-edit-textarea-min-height, 60px);
    max-height: var(--loquix-edit-textarea-max-height, 300px);
    padding: var(--loquix-edit-padding, 8px 10px);
    border: 1px solid var(--loquix-edit-border-color, var(--loquix-border-color, #d1d5db));
    border-radius: var(--loquix-edit-border-radius, 8px);
    background: var(--loquix-edit-textarea-bg, var(--loquix-surface-color, #fff));
    color: var(--loquix-text-color, #1e293b);
    font-family: inherit;
    font-size: inherit;
    line-height: 1.5;
    resize: none;
    overflow-y: auto;
    box-sizing: border-box;
    transition: border-color var(--loquix-transition-duration, 200ms)
      var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .textarea:focus {
    outline: none;
    border-color: var(
      --loquix-edit-focus-color,
      var(--loquix-input-focus-color, var(--loquix-ai-color, #7c3aed))
    );
  }

  .textarea::placeholder {
    color: var(--loquix-text-muted-color, #94a3b8);
  }

  ::slotted([slot='editor-footer']) {
    margin-top: 6px;
    font-size: 0.75rem;
    color: var(--loquix-text-muted-color, #94a3b8);
  }

  .editor-actions {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--loquix-edit-button-gap, 8px);
    margin-top: 8px;
  }

  .cancel-btn {
    padding: 6px 14px;
    border: 1px solid var(--loquix-border-color, #e2e8f0);
    border-radius: 6px;
    background: var(--loquix-surface-color, #fff);
    color: var(--loquix-text-color, #374151);
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 500;
    cursor: pointer;
    transition:
      background var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      border-color var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .cancel-btn:hover {
    background: var(--loquix-surface-secondary-bg, #f3f4f6);
    border-color: var(--loquix-border-color-hover, #d1d5db);
  }

  .submit-btn {
    padding: 6px 16px;
    border: none;
    border-radius: 6px;
    background: var(--loquix-ai-color, #7c3aed);
    color: #fff;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 500;
    cursor: pointer;
    transition:
      background var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      opacity var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .submit-btn:hover:not(:disabled) {
    background: var(--loquix-ai-color-hover, #6d28d9);
  }

  .submit-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  /* ── Composer editing badge ── */

  .editing-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 12px;
    border-radius: 9999px;
    background: var(--loquix-edit-highlight-color, var(--loquix-ai-color, #7c3aed));
    color: #fff;
    font-size: 0.75rem;
    font-weight: 500;
  }

  .editing-badge svg {
    width: 12px;
    height: 12px;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
`,ha=Object.defineProperty,ke=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&ha(e,t,i),i},Wo=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.mode="inline",this.messageId="",this.content="",this.editing=!1,this.disabled=!1,this.placeholder="",this._editText="",this._originalContent=""}startEditing(){this.editing||(this._originalContent=this.content,this._editText=this.content,this.editing=!0,this.dispatchEvent(D("loquix-edit-start",{messageId:this.messageId,content:this.content})),this.mode==="inline"&&this.updateComplete.then(()=>this._focusTextarea()))}cancelEditing(){this.editing&&(this.editing=!1,this._editText="",this.dispatchEvent(D("loquix-edit-cancel",{messageId:this.messageId})))}completeEdit(e){let t=this._originalContent;this.editing=!1,this._editText="",this.dispatchEvent(D("loquix-edit-submit",{messageId:this.messageId,oldContent:t,newContent:e}))}_handleTriggerClick(){this.startEditing()}_handleSubmit(){this._canSubmit&&this.completeEdit(this._editText)}_handleCancel(){this.cancelEditing()}_handleInput(e){let t=e.target;this._editText=t.value,this._autoResize(t)}_handleKeydown(e){if(e.key==="Escape"){e.preventDefault(),this._handleCancel();return}e.key==="Enter"&&(e.metaKey||e.ctrlKey)&&(e.preventDefault(),this._handleSubmit())}_autoResize(e){e.style.height="auto",e.style.height=`${e.scrollHeight}px`}_focusTextarea(){let e=this._textareaEl;e&&(e.focus(),e.selectionStart=e.selectionEnd=e.value.length,this._autoResize(e))}get _canSubmit(){let e=this._editText.trim();return e.length>0&&e!==this._originalContent.trim()}updated(e){e.has("editing")&&this.editing&&!this._originalContent&&(this._originalContent=this.content,this._editText=this.content,this.mode==="inline"&&this.updateComplete.then(()=>this._focusTextarea())),e.has("editing")&&!this.editing&&(this._originalContent="")}_renderTrigger(){return y`
      <button
        part="trigger"
        class="trigger"
        aria-label=${this._localize.term("actionEdit.triggerLabel")}
        ?disabled=${this.disabled}
        @click=${this._handleTriggerClick}
      >
        <slot name="icon">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"></path>
            <path d="m15 5 4 4"></path>
          </svg>
        </slot>
      </button>
    `}_renderInlineEditor(){return y`
      <div class="editor">
        <textarea
          part="textarea"
          class="textarea"
          aria-label=${this._localize.term("actionEdit.textareaLabel")}
          .value=${this._editText}
          placeholder=${this.placeholder}
          @input=${this._handleInput}
          @keydown=${this._handleKeydown}
        ></textarea>
        <slot name="editor-footer"></slot>
        <div part="actions" class="editor-actions">
          <button part="cancel-button" class="cancel-btn" @click=${this._handleCancel}>
            ${this.cancelLabel??this._localize.term("actionEdit.cancelLabel")}
          </button>
          <button
            part="submit-button"
            class="submit-btn"
            ?disabled=${!this._canSubmit}
            @click=${this._handleSubmit}
          >
            ${this.submitLabel??this._localize.term("actionEdit.submitLabel")}
          </button>
        </div>
      </div>
    `}_renderComposerBadge(){return y`
      <slot name="editing-indicator">
        <span part="editing-badge" class="editing-badge">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"></path>
            <path d="m15 5 4 4"></path>
          </svg>
          ${this._localize.term("actionEdit.editingBadge")}
        </span>
      </slot>
    `}render(){return this.editing?this.mode==="inline"?this._renderInlineEditor():this._renderComposerBadge():this._renderTrigger()}};Wo.styles=[pa];var he=Wo;ke([m({reflect:!0})],he.prototype,"mode");ke([m({attribute:"message-id"})],he.prototype,"messageId");ke([m()],he.prototype,"content");ke([m({type:Boolean,reflect:!0})],he.prototype,"editing");ke([m({type:Boolean,reflect:!0})],he.prototype,"disabled");ke([m({attribute:"submit-label"})],he.prototype,"submitLabel");ke([m({attribute:"cancel-label"})],he.prototype,"cancelLabel");ke([m()],he.prototype,"placeholder");ke([pe()],he.prototype,"_editText");ke([kt(".textarea")],he.prototype,"_textareaEl");customElements.get("loquix-action-edit")||customElements.define("loquix-action-edit",he);var da=P`
  :host {
    display: block;
  }

  /* Hover position: hidden by default, visible on host hover */
  :host([position='hover']) .toolbar {
    opacity: 0;
    pointer-events: none;
    transition: opacity var(--loquix-transition-duration, 200ms)
      var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  :host([position='hover']:hover) .toolbar,
  :host([position='hover']:focus-within) .toolbar {
    opacity: 1;
    pointer-events: auto;
  }

  /* Always visible */
  :host([position='always']) .toolbar {
    opacity: 1;
  }

  /* Show only after streaming completes (handled via host attribute externally) */
  :host([position='on-complete']) .toolbar {
    opacity: 1;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: var(--loquix-actions-gap, 0.25rem);
    padding: var(--loquix-actions-padding, 0.125rem 0);
  }

  :host([direction='vertical']) .toolbar {
    flex-direction: column;
  }
`,fa=Object.defineProperty,vi=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&fa(e,t,i),i},Go=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.direction="horizontal",this.position="hover"}_renderUserDefaults(){return y` <loquix-action-edit></loquix-action-edit> `}_renderAssistantDefaults(){return y`
      <loquix-action-copy></loquix-action-copy>
      <loquix-action-button
        action="loquix-regenerate"
        label=${this._localize.term("messageActions.regenerate")}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <polyline points="23 4 23 10 17 10"></polyline>
          <polyline points="1 20 1 14 7 14"></polyline>
          <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path>
        </svg>
      </loquix-action-button>
      <loquix-action-feedback sentiment="positive"></loquix-action-feedback>
      <loquix-action-feedback sentiment="negative"></loquix-action-feedback>
    `}_renderSystemDefaults(){return y`<loquix-action-copy></loquix-action-copy>`}render(){let e=this.messageRole==="user",t=this.messageRole==="assistant",o=e?this._renderUserDefaults():t?this._renderAssistantDefaults():this._renderSystemDefaults();return y`
      <div
        part="toolbar"
        class="toolbar"
        role="toolbar"
        aria-label=${this._localize.term("messageActions.toolbarLabel")}
      >
        <slot>${o}</slot>
      </div>
    `}};Go.styles=[da];var Gt=Go;vi([m({reflect:!0})],Gt.prototype,"direction");vi([m({type:String,reflect:!0})],Gt.prototype,"position");vi([m({type:String,attribute:"message-role",reflect:!0})],Gt.prototype,"messageRole");customElements.get("loquix-message-actions")||customElements.define("loquix-message-actions",Gt);var ga=P`
  :host {
    display: inline-flex;
  }

  .container {
    display: inline-flex;
    align-items: center;
    gap: var(--loquix-typing-gap, 0.5rem);
    padding: var(--loquix-typing-padding, 0.5rem 0.75rem);
    background: var(--loquix-typing-bg, var(--loquix-surface-secondary-bg, #f9fafb));
    border-radius: var(--loquix-typing-border-radius, var(--loquix-border-radius, 12px));
    font-family: var(--loquix-font-family, sans-serif);
    font-size: var(--loquix-typing-font-size, 0.8125rem);
    color: var(--loquix-typing-text-color, var(--loquix-text-secondary-color, #6b7280));
    line-height: 1.4;
  }

  /* --- Dots variant --- */
  .dots {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }

  .dot {
    width: var(--loquix-typing-dot-size, 6px);
    height: var(--loquix-typing-dot-size, 6px);
    border-radius: 50%;
    background: var(--loquix-typing-dot-color, var(--loquix-ai-color, #7c3aed));
    animation: loquix-bounce 1.4s ease-in-out infinite both;
  }

  .dot:nth-child(1) {
    animation-delay: 0s;
  }

  .dot:nth-child(2) {
    animation-delay: 0.16s;
  }

  .dot:nth-child(3) {
    animation-delay: 0.32s;
  }

  @keyframes loquix-bounce {
    0%,
    80%,
    100% {
      transform: scale(0);
      opacity: 0.4;
    }
    40% {
      transform: scale(1);
      opacity: 1;
    }
  }

  /* --- Text / Steps variants --- */
  .text {
    color: inherit;
  }
`,ma=Object.defineProperty,Vo=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&ma(e,t,i),i},Zo=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.variant="dots"}_renderDots(){return y`
      <span class="dots" aria-hidden="true">
        <span part="dot" class="dot"></span>
        <span part="dot" class="dot"></span>
        <span part="dot" class="dot"></span>
      </span>
    `}render(){let e=this.variant==="dots",t=this.variant==="text"?this.message??this._localize.term("typingIndicator.thinkingMessage"):this.variant==="steps"?this.message??this._localize.term("typingIndicator.workingMessage"):S;return y`
      <div
        part="container"
        class="container"
        role="status"
        aria-label="${e?this._localize.term("typingIndicator.ariaLabel"):""}"
      >
        ${e?this._renderDots():S}
        ${t!==S?y`<span class="text">${t}</span>`:S}
      </div>
    `}};Zo.styles=[ga];var Ar=Zo;Vo([m({type:String,reflect:!0})],Ar.prototype,"variant");Vo([m({type:String})],Ar.prototype,"message");customElements.get("loquix-typing-indicator")||customElements.define("loquix-typing-indicator",Ar);var ba=P`
  :host {
    display: block;
    width: 100%;
  }

  .container {
    display: flex;
    align-items: flex-start;
    gap: var(--loquix-message-gap, 12px);
    max-width: var(--loquix-message-max-width, 100%);
    padding: 4px 0;
  }

  /* User messages: align to the right */
  :host([sender='user']) .container {
    flex-direction: row-reverse;
  }

  /* ── Avatar column ── */

  .avatar-column {
    display: flex;
    flex-direction: column;
    align-items: center;
    flex-shrink: 0;
  }

  /* ── Message area ── */

  .message-area {
    flex: 1;
    min-width: 0;
  }

  /* ── Bubble group: constrains bubble + bottom-actions to same width ── */

  .bubble-group {
    display: flex;
    flex-direction: column;
    width: fit-content;
    max-width: 80%;
  }

  /* Expand bubble-group when editing for comfortable text input */
  .bubble-group:has(.bubble--editing) {
    width: 100%;
  }

  /* ── Bubble column: wraps above-bubble slot, bubble, and below-bubble slot ── */

  .bubble-column {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  /* Spacing between slotted attachments and the bubble */
  .bubble-column > ::slotted([slot='above-bubble']) {
    margin-bottom: var(--loquix-message-attachments-spacing, 8px);
  }

  .bubble-column > ::slotted([slot='below-bubble']) {
    margin-top: var(--loquix-message-attachments-spacing, 8px);
  }

  .bubble-group:has(.bubble--editing) .bubble-column {
    width: 100%;
  }

  :host([sender='user']) .bubble-group {
    margin-left: auto;
  }

  .bubble {
    border-radius: var(--loquix-message-bubble-radius, 12px);
    padding: var(--loquix-message-bubble-padding, 10px 14px);
    background: var(--loquix-message-assistant-bg, transparent);
    color: var(--loquix-text-color, #1e293b);
    word-wrap: break-word;
    overflow-wrap: break-word;
  }

  :host([sender='user']) .bubble {
    background: var(--loquix-message-user-bg, #f8fafc);
  }

  /* Editing state — expand bubble to fill bubble-group width for comfortable editing */
  .bubble--editing {
    width: 100%;
    box-sizing: border-box;
  }

  /* Error state */
  :host([status='error']) .bubble {
    border: 1px solid var(--loquix-message-error-border-color, #ef4444);
  }

  .header {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 4px;
    font-size: 0.75rem;
    color: var(--loquix-text-muted-color, #64748b);
  }

  .model {
    font-weight: 500;
  }

  .timestamp {
    font-size: 0.6875rem;
  }

  .content {
    position: relative;
    line-height: 1.5;
    font-size: var(--loquix-message-font-size, 0.875rem);
    overflow: hidden;
    transition: max-height 300ms var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  /* Remove top/bottom margin on standard HTML elements (which have
     user-agent margins) to avoid extra spacing alongside bubble padding.
     Uses :where() so custom elements (e.g. loquix-follow-up-suggestions)
     keep their own :host margins intact. */
  .content
    ::slotted(
      :where(p, div, ul, ol, dl, h1, h2, h3, h4, h5, h6, blockquote, pre, figure, hr, table)
    ) {
    margin-top: 0;
    margin-bottom: 0;
  }

  .content--collapsed {
    overflow: hidden;
  }

  .content-fade {
    position: absolute;
    bottom: 0;
    left: 0;
    right: 0;
    height: 48px;
    pointer-events: none;
    background: linear-gradient(to bottom, transparent, var(--loquix-message-user-bg, #f8fafc));
  }

  .show-more {
    position: relative;
    z-index: 1;
    display: inline-block;
    margin-top: 4px;
    padding: 0;
    border: none;
    background-color: var(--loquix-message-show-more-bg, var(--loquix-message-user-bg, #f8fafc));
    color: var(--loquix-message-show-more-color, var(--loquix-ai-color, #7c3aed));
    font-size: 0.8125rem;
    font-family: inherit;
    cursor: pointer;
  }

  .show-more:hover {
    text-decoration: underline;
  }

  /* ── Actions toolbar (outside bubble) ── */

  .actions {
    margin-top: 4px;
    opacity: 0;
    pointer-events: none;
    transition: opacity var(--loquix-transition-duration, 200ms)
      var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  :host(:hover) .actions,
  :host(:focus-within) .actions {
    opacity: 1;
    pointer-events: auto;
  }

  /* Hide actions when not complete */
  :host(:not([status='complete'])) .actions {
    display: none;
  }

  /* ── Bottom positions: actions inside bubble-group ── */

  :host([actions-position='bottom-start']) .bubble-group .actions,
  :host(:not([actions-position])) .bubble-group .actions {
    align-self: flex-start;
  }

  :host([actions-position='bottom-end']) .bubble-group .actions {
    align-self: flex-end;
  }

  /* ── Inline positions ── */

  /* Inline-opposite: bubble-group becomes a row so actions sit next to bubble */
  .bubble-group--inline {
    flex-direction: row;
    align-items: flex-start;
    gap: 4px;
  }

  .bubble-group--inline > .bubble-column {
    flex: 1;
    min-width: 0;
  }

  .bubble-group--inline .actions {
    margin-top: 0;
  }

  /* Avatar-side inline: actions stacked under avatar */
  .avatar-column .actions {
    margin-top: 8px;
  }

  /* Error bar */
  .error-bar {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 8px;
    font-size: 0.75rem;
  }

  .error-message {
    color: var(--loquix-message-error-text-color, #dc2626);
  }

  .retry-button {
    border: 1px solid var(--loquix-message-error-border-color, #ef4444);
    background: transparent;
    color: var(--loquix-message-error-text-color, #dc2626);
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 0.75rem;
    cursor: pointer;
    transition: background var(--loquix-transition-duration, 200ms)
      var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .retry-button:hover {
    background: var(--loquix-message-retry-hover-bg, rgba(239, 68, 68, 0.08));
  }
`,xa=Object.defineProperty,se=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&xa(e,t,i),i},Yo=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.sender="assistant",this.status="complete",this.privateMode=!1,this.showAvatar=!1,this.avatarSize="sm",this.actionsPosition="bottom-start",this.collapseHeight=120,this._collapsed=!0,this._overflows=!1,this._editing=!1,this._editContent="",this._editSubmitLabel="",this._editCancelLabel="",this._editPlaceholder="",this._resizeObserver=null,this._dispatching=!1,this._onCopy=e=>{if(this._dispatching)return;e.stopPropagation();let t=this._getMessageText();navigator.clipboard.writeText(t).catch(()=>{}),this._dispatching=!0,this.dispatchEvent(D("loquix-copy",{messageId:this.messageId??"",content:t})),this._dispatching=!1},this._onRegenerate=e=>{this._dispatching||(e.stopPropagation(),this._dispatching=!0,this.dispatchEvent(D("loquix-regenerate",{messageId:this.messageId??""})),this._dispatching=!1)},this._onFeedback=e=>{if(this._dispatching)return;e.stopPropagation();let t=e.detail;this._dispatching=!0,this.dispatchEvent(D("loquix-feedback",{messageId:this.messageId??"",sentiment:t?.sentiment??"positive"})),this._dispatching=!1},this._onEditStart=e=>{var t,o,i;if(this._dispatching)return;e.stopPropagation();let s=e.target,c=(((t=s?.tagName)==null?void 0:t.toLowerCase())==="loquix-action-edit"?s.content:"")||this._getMessageText();this._editContent=c;let l=((o=s?.getAttribute)==null?void 0:o.call(s,"mode"))??"inline";((i=s?.tagName)==null?void 0:i.toLowerCase())==="loquix-action-edit"?(this._editSubmitLabel=s.getAttribute("submit-label")??"",this._editCancelLabel=s.getAttribute("cancel-label")??"",this._editPlaceholder=s.getAttribute("placeholder")??""):(this._editSubmitLabel="",this._editCancelLabel="",this._editPlaceholder=""),l==="inline"&&(this._editing=!0),this._dispatching=!0,this.dispatchEvent(D("loquix-edit-start",{messageId:this.messageId??"",content:c})),this._dispatching=!1},this._onEditSubmit=e=>{if(this._dispatching)return;e.stopPropagation();let t=e.detail;this._editing=!1,this._editContent="",this._resetEditTriggers(),this._dispatching=!0,this.dispatchEvent(D("loquix-edit-submit",{messageId:this.messageId??"",oldContent:t?.oldContent??"",newContent:t?.newContent??""})),this._dispatching=!1},this._onEditCancel=e=>{this._dispatching||(e.stopPropagation(),this._editing=!1,this._editContent="",this._resetEditTriggers(),this._dispatching=!0,this.dispatchEvent(D("loquix-edit-cancel",{messageId:this.messageId??""})),this._dispatching=!1)}}connectedCallback(){super.connectedCallback(),this.addEventListener("loquix-copy",this._onCopy),this.addEventListener("loquix-regenerate",this._onRegenerate),this.addEventListener("loquix-feedback",this._onFeedback),this.addEventListener("loquix-edit-start",this._onEditStart),this.addEventListener("loquix-edit-submit",this._onEditSubmit),this.addEventListener("loquix-edit-cancel",this._onEditCancel)}firstUpdated(){this.sender==="user"&&this.collapseHeight>0&&this._observeContent()}updated(e){var t;e.has("collapseHeight")&&this.sender==="user"&&(this.collapseHeight>0?(this._resizeObserver||this._observeContent(),this._checkOverflow()):((t=this._resizeObserver)==null||t.disconnect(),this._resizeObserver=null,this._overflows=!1))}disconnectedCallback(){var e;super.disconnectedCallback(),this.removeEventListener("loquix-copy",this._onCopy),this.removeEventListener("loquix-regenerate",this._onRegenerate),this.removeEventListener("loquix-feedback",this._onFeedback),this.removeEventListener("loquix-edit-start",this._onEditStart),this.removeEventListener("loquix-edit-submit",this._onEditSubmit),this.removeEventListener("loquix-edit-cancel",this._onEditCancel),(e=this._resizeObserver)==null||e.disconnect(),this._resizeObserver=null}_observeContent(){let e=this._contentEl;e&&(this._resizeObserver=new ResizeObserver(()=>this._checkOverflow()),this._resizeObserver.observe(e))}_checkOverflow(){let e=this._contentEl;if(e){if(this.collapseHeight<=0){this._overflows=!1;return}this._overflows=e.scrollHeight>this.collapseHeight}}_handleToggleCollapse(){this._collapsed=!this._collapsed}get _isCollapsed(){return this._editing?!1:this.sender==="user"&&this.collapseHeight>0&&this._overflows&&this._collapsed}_renderShowMore(){return this.sender!=="user"||this.collapseHeight<=0||!this._overflows||this._editing?S:y`
      <button
        class="show-more"
        aria-expanded=${!this._collapsed}
        @click=${this._handleToggleCollapse}
      >
        ${this._collapsed?this._localize.term("messageItem.showMore"):this._localize.term("messageItem.showLess")}
      </button>
    `}_renderHeader(){let e=this.model&&!this.privateMode,t=!!this.timestamp;return!e&&!t?S:y`
      <div part="header" class="header">
        <slot name="header">
          ${e?y`<span class="model">${this.model}</span>`:S}
          ${t?y`<time class="timestamp">${this.timestamp}</time>`:S}
        </slot>
      </div>
    `}_renderContent(){return this._editing&&this.sender==="user"?y`
        <loquix-action-edit
          editing
          mode="inline"
          message-id=${this.messageId??""}
          .content=${this._editContent}
          submit-label=${this._editSubmitLabel||this._localize.term("actionEdit.submitLabel")}
          cancel-label=${this._editCancelLabel||this._localize.term("actionEdit.cancelLabel")}
          placeholder=${this._editPlaceholder||""}
        ></loquix-action-edit>
      `:this.status==="streaming"?y`
        <slot>
          <loquix-typing-indicator variant="dots"></loquix-typing-indicator>
        </slot>
      `:this.status==="pending"?y` <loquix-typing-indicator variant="dots"></loquix-typing-indicator> `:y`<slot></slot>`}_getMessageText(){var e;let t=(e=this.shadowRoot)==null?void 0:e.querySelector("slot:not([name])");return t?t.assignedElements().filter(o=>!o.matches("loquix-message-attachments")).map(o=>o.textContent??"").join(`
`).trim():""}_resetEditTriggers(){this.querySelectorAll("loquix-action-edit").forEach(e=>{e.editing=!1})}get _isInline(){return this.actionsPosition==="inline-start"||this.actionsPosition==="inline-end"}get _inlineOnAvatarSide(){return this._isInline?this.sender==="user"?this.actionsPosition==="inline-end":this.actionsPosition==="inline-start":!1}_renderActions(){if(this.status!=="complete"||this._editing)return S;let e=this._isInline?"vertical":"horizontal";return y`
      <div part="actions" class="actions">
        <slot name="actions">
          <loquix-message-actions
            message-role=${this.sender}
            position="always"
            direction=${e}
          ></loquix-message-actions>
        </slot>
      </div>
    `}_renderErrorRetry(){return this.status!=="error"?S:y`
      <div class="error-bar">
        <span class="error-message">${this._localize.term("messageItem.errorText")}</span>
        <button
          class="retry-button"
          aria-label=${this._localize.term("messageItem.retryLabel")}
          @click=${this._handleRetry}
        >
          ${this._localize.term("messageItem.retryLabel")}
        </button>
      </div>
    `}_handleRetry(){this.dispatchEvent(new CustomEvent("loquix-regenerate",{bubbles:!0,composed:!0,detail:{messageId:this.messageId??""}}))}render(){let e=this._isInline&&this._inlineOnAvatarSide,t=this._isInline&&!this._inlineOnAvatarSide,o=!this._isInline,i=t&&this.actionsPosition==="inline-start",s=t&&this.actionsPosition==="inline-end";return y`
      <div part="container" class="container">
        ${this.showAvatar?y`
              <div class="avatar-column">
                <slot name="avatar">
                  ${this.sender==="user"?y`<loquix-message-avatar
                        name=${this._localize.term("messageItem.userAvatar")}
                        size=${this.avatarSize}
                      ></loquix-message-avatar>`:y`<loquix-message-avatar
                        state=${this.status==="streaming"?"streaming":"idle"}
                        size=${this.avatarSize}
                      ></loquix-message-avatar>`}
                </slot>
                ${e?this._renderActions():S}
              </div>
            `:S}

        <div class="message-area">
          <div class="bubble-group ${t?"bubble-group--inline":""}">
            ${i?this._renderActions():S}
            <div part="bubble-column" class="bubble-column">
              <slot name="above-bubble"></slot>
              <div part="bubble" class="bubble ${this._editing?"bubble--editing":""}">
                ${this._renderHeader()}
                <div
                  class="content ${this._isCollapsed?"content--collapsed":""}"
                  style=${this._isCollapsed?`max-height: ${this.collapseHeight}px`:""}
                >
                  ${this._renderContent()}
                  ${this._isCollapsed?y`<div class="content-fade"></div>`:S}
                </div>
                ${this._renderErrorRetry()}
              </div>
              ${this._renderShowMore()}
              <slot name="below-bubble"></slot>
            </div>
            ${s?this._renderActions():S}
            ${o?this._renderActions():S}
          </div>
        </div>

        <slot name="footer"></slot>
      </div>
    `}};Yo.styles=[ba];var ee=Yo;se([m({type:String,reflect:!0})],ee.prototype,"sender");se([m({type:String,reflect:!0})],ee.prototype,"status");se([m({type:String})],ee.prototype,"model");se([m({type:String})],ee.prototype,"timestamp");se([m({type:String,attribute:"message-id"})],ee.prototype,"messageId");se([m({type:Boolean,attribute:"private-mode",reflect:!0})],ee.prototype,"privateMode");se([m({type:Boolean,attribute:"show-avatar",reflect:!0})],ee.prototype,"showAvatar");se([m({type:String,attribute:"avatar-size"})],ee.prototype,"avatarSize");se([m({attribute:"actions-position",reflect:!0})],ee.prototype,"actionsPosition");se([m({type:Number,attribute:"collapse-height"})],ee.prototype,"collapseHeight");se([pe()],ee.prototype,"_collapsed");se([pe()],ee.prototype,"_overflows");se([kt(".content")],ee.prototype,"_contentEl");se([pe()],ee.prototype,"_editing");se([pe()],ee.prototype,"_editContent");customElements.get("loquix-message-item")||customElements.define("loquix-message-item",ee);var Sr=class{constructor(e){this._bindings=[],this._target=null,this._onKeyDown=t=>{if(!(t.isComposing||t.keyCode===229)){for(let o of this._bindings)if(this._matchesBinding(t,o)){o.handler(t);return}}},this.host=e,e.addController(this)}hostConnected(){this.attach(this.host)}hostDisconnected(){this.detach()}attach(e){this.detach(),this._target=e,e.addEventListener("keydown",this._onKeyDown)}detach(){this._target&&(this._target.removeEventListener("keydown",this._onKeyDown),this._target=null)}addBinding(e){this._bindings.push(e)}removeBinding(e){this._bindings=this._bindings.filter(t=>t.key!==e)}clearBindings(){this._bindings=[]}_matchesBinding(e,t){return!(e.key!==t.key||t.ctrl&&!e.ctrlKey||t.shift&&!e.shiftKey||t.alt&&!e.altKey||t.meta&&!e.metaKey||!t.ctrl&&e.ctrlKey||!t.shift&&e.shiftKey||!t.alt&&e.altKey||!t.meta&&e.metaKey)}};var Er=class{constructor(e,t){this._textarea=null,this._minRows=1,this._maxRows=10,this._onInput=()=>{this.resize()},this.host=e,e.addController(this),t?.minRows&&(this._minRows=t.minRows),t?.maxRows&&(this._maxRows=t.maxRows)}hostConnected(){}hostDisconnected(){this.detach()}attach(e){this.detach(),this._textarea=e,e.addEventListener("input",this._onInput),this.resize()}detach(){this._textarea&&(this._textarea.removeEventListener("input",this._onInput),this._textarea=null)}resize(){let e=this._textarea;if(!e)return;e.style.height="auto";let t=getComputedStyle(e),o=parseFloat(t.lineHeight)||parseFloat(t.fontSize)*1.2,i=parseFloat(t.paddingTop)||0,s=parseFloat(t.paddingBottom)||0,a=parseFloat(t.borderTopWidth)||0,c=parseFloat(t.borderBottomWidth)||0,l=o*this._minRows+i+s+a+c,f=o*this._maxRows+i+s+a+c,h=e.scrollHeight,b=Math.min(Math.max(h,l),f);e.style.height=`${b}px`,e.style.overflowY=h>f?"auto":"hidden"}};var _a=P`
  :host {
    display: block;
    width: 100%;
  }

  :host([disabled]) {
    opacity: 0.5;
    pointer-events: none;
  }

  .container {
    display: flex;
    width: 100%;
  }

  .input {
    width: 100%;
    margin: 0;
    box-sizing: border-box;
    resize: none;
    border: 1px solid var(--loquix-input-border-color, var(--loquix-border-color, #e2e8f0));
    border-radius: var(--loquix-input-border-radius, 8px);
    padding: var(--loquix-input-padding, 10px 12px);
    font-family: var(--loquix-input-font-family, var(--loquix-font-family, sans-serif));
    font-size: var(--loquix-input-font-size, 0.875rem);
    line-height: 1.5;
    color: var(--loquix-input-color, var(--loquix-text-color, #1e293b));
    background: var(--loquix-input-bg, var(--loquix-surface-color, #ffffff));
    outline: none;
    transition:
      border-color var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      box-shadow var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .input::placeholder {
    color: var(--loquix-input-placeholder-color, #94a3b8);
  }

  .input:focus {
    border-color: var(--loquix-input-focus-border-color, var(--loquix-ai-color, #7c3aed));
    box-shadow: 0 0 0 2px var(--loquix-input-focus-ring-color, rgba(124, 58, 237, 0.15));
  }

  .input:disabled {
    cursor: not-allowed;
    background: var(--loquix-input-disabled-bg, #f1f5f9);
  }

  /* Variant styles */
  :host([variant='inline']) .input {
    border: none;
    border-bottom: 1px solid var(--loquix-input-border-color, var(--loquix-border-color, #e2e8f0));
    border-radius: 0;
    padding: var(--loquix-input-padding, 6px 0);
  }

  :host([variant='inline']) .input:focus {
    box-shadow: none;
    border-bottom-color: var(--loquix-input-focus-border-color, var(--loquix-ai-color, #7c3aed));
  }

  :host([variant='command']) .input {
    font-family: var(--loquix-mono-font-family, 'SF Mono', 'Fira Code', monospace);
    border-radius: var(--loquix-input-border-radius, 4px);
    background: var(--loquix-input-command-bg, #1e293b);
    color: var(--loquix-input-command-color, #e2e8f0);
    padding: var(--loquix-input-padding, 12px);
  }

  :host([variant='panel']) .input {
    border-radius: 0;
    border: none;
    border-top: 1px solid var(--loquix-input-border-color, var(--loquix-border-color, #e2e8f0));
    padding: var(--loquix-input-padding, 12px 16px);
  }

  :host([variant='panel']) .input:focus {
    box-shadow: none;
  }
`,va=Object.defineProperty,We=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&va(e,t,i),i},Ko=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.variant="chat",this.value="",this.rows=1,this.autoResize=!0,this.submitOnEnter=!0,this.disabled=!1,this._keyboard=new Sr(this),this._resize=new Er(this)}connectedCallback(){super.connectedCallback(),this.hasUpdated&&this._textarea&&this._attachControllers(this._textarea)}firstUpdated(){let e=this._textarea;e&&this._attachControllers(e)}updated(e){e.has("autoResize")&&this._textarea&&(this.autoResize?this._resize.attach(this._textarea):this._resize.detach())}_attachControllers(e){this._keyboard.attach(e),this._keyboard.addBinding({key:"Enter",handler:t=>{this.submitOnEnter&&(t.preventDefault(),this._handleSubmit())}}),this.autoResize&&this._resize.attach(e)}_handleInput(e){let t=e.target;this.value=t.value,this.dispatchEvent(D("loquix-change",{value:this.value}))}_handlePaste(e){var t,o;let i=Array.from(((t=e.clipboardData)==null?void 0:t.files)??[]);if(i.length===0&&((o=e.clipboardData)!=null&&o.items)){for(let s of Array.from(e.clipboardData.items))if(s.kind==="file"){let a=s.getAsFile();a&&i.push(a)}}i.length!==0&&(e.preventDefault(),this.dispatchEvent(D("loquix-paste-files",{files:i})))}_handleSubmit(){let e=this.value.trim();e&&(this.dispatchEvent(D("loquix-submit",{content:e})),this.value="",this._textarea&&(this._textarea.value=""),this._resize.resize())}render(){return y`
      <div part="container" class="container">
        <textarea
          part="input"
          class="input"
          aria-label=${this.placeholder??this._localize.term("promptInput.placeholder")}
          .value=${this.value}
          rows=${this.rows}
          placeholder=${this.placeholder??this._localize.term("promptInput.placeholder")}
          ?disabled=${this.disabled}
          @input=${this._handleInput}
          @paste=${this._handlePaste}
        ></textarea>
      </div>
    `}};Ko.styles=[_a];var we=Ko;We([m({type:String,reflect:!0})],we.prototype,"variant");We([m({type:String})],we.prototype,"value");We([m({type:Number})],we.prototype,"rows");We([m({type:Boolean,attribute:"auto-resize"})],we.prototype,"autoResize");We([m({type:Boolean,attribute:"submit-on-enter"})],we.prototype,"submitOnEnter");We([m({type:String})],we.prototype,"placeholder");We([m({type:Boolean,reflect:!0})],we.prototype,"disabled");We([kt("textarea")],we.prototype,"_textarea");customElements.get("loquix-prompt-input")||customElements.define("loquix-prompt-input",we);var ya=P`
  :host {
    display: block;
    position: relative;
  }

  /* === Content wrapper (holds slotted children) === */

  .content {
    transition:
      filter 0.2s ease-out,
      opacity 0.2s ease-out;
  }

  :host([drag-over]) .content {
    filter: blur(var(--loquix-drop-zone-content-blur, 1.5px));
    opacity: var(--loquix-drop-zone-content-opacity, 0.5);
  }

  /* === Overlay (always in DOM for CSS transition) === */

  .overlay {
    position: absolute;
    inset: var(--loquix-drop-zone-overlay-inset, 0);
    z-index: 10;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border-radius: var(--loquix-drop-zone-border-radius, 16px);
    border: 2px dashed var(--loquix-drop-zone-border-color, var(--loquix-ai-color, #7c3aed));
    background: var(--loquix-drop-zone-bg, rgba(124, 58, 237, 0.06));
    backdrop-filter: blur(var(--loquix-drop-zone-overlay-blur, 2px));
    color: var(--loquix-drop-zone-color, var(--loquix-ai-color, #7c3aed));
    pointer-events: none;
    opacity: 0;
    transition:
      opacity 0.2s ease-out,
      backdrop-filter 0.2s ease-out;
  }

  :host([drag-over]) .overlay {
    opacity: 1;
  }

  /* === Overlay icon === */

  .overlay__icon {
    width: var(--loquix-drop-zone-icon-size, 40px);
    height: var(--loquix-drop-zone-icon-size, 40px);
    opacity: 0.8;
  }

  .overlay__icon svg {
    width: 100%;
    height: 100%;
  }

  /* === Overlay label === */

  .overlay__label {
    font-family: var(--loquix-font-family, system-ui, -apple-system, sans-serif);
    font-size: 13px;
    font-weight: 500;
  }
`,ka=Object.defineProperty,Vt=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&ka(e,t,i),i},Xo=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.disabled=!1,this.accept="",this.multiple=!0,this._dragCounter=0,this._boundGlobalDragEnd=this._handleGlobalDragEnd.bind(this),this._plusSvg=je`<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
    <circle cx="24" cy="24" r="20"/>
    <line x1="24" y1="14" x2="24" y2="34"/>
    <line x1="14" y1="24" x2="34" y2="24"/>
  </svg>`}connectedCallback(){super.connectedCallback(),document.addEventListener("dragend",this._boundGlobalDragEnd)}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("dragend",this._boundGlobalDragEnd)}willUpdate(e){e.has("disabled")&&this.disabled&&(this._dragCounter=0)}updated(e){this._dragCounter>0&&!this.disabled?this.setAttribute("drag-over",""):this.removeAttribute("drag-over"),e.has("overlayInset")&&(this.overlayInset!=null?this.style.setProperty("--loquix-drop-zone-overlay-inset",this.overlayInset):this.style.removeProperty("--loquix-drop-zone-overlay-inset"))}_hasFiles(e){var t;let o=(t=e.dataTransfer)==null?void 0:t.types;return o?typeof o.contains=="function"?o.contains("Files"):Array.prototype.includes.call(o,"Files"):!1}_handleDragEnter(e){if(e.preventDefault(),!this._hasFiles(e)||this.disabled)return;let t=this._dragCounter;this._dragCounter++,t===0&&this.requestUpdate()}_handleDragOver(e){(this._hasFiles(e)||this._dragCounter>0)&&(e.preventDefault(),!this.disabled&&e.dataTransfer&&(e.dataTransfer.dropEffect="copy"))}_handleDragLeave(e){if(e.preventDefault(),!this._hasFiles(e)||this.disabled)return;let t=this._dragCounter;this._dragCounter=Math.max(0,this._dragCounter-1),t===1&&this.requestUpdate()}_handleDrop(e){var t;(this._hasFiles(e)||this._dragCounter>0)&&e.preventDefault();let o=this._dragCounter>0;if(this._dragCounter=0,o&&this.requestUpdate(),this.disabled)return;let i=(t=e.dataTransfer)==null?void 0:t.files;if(!i?.length)return;let s=this._filterFiles(i);s.length!==0&&this.dispatchEvent(D("loquix-drop",{files:s}))}_handleGlobalDragEnd(){this._dragCounter>0&&(this._dragCounter=0,this.requestUpdate())}_filterFiles(e){let t=Array.from(e);if(this.accept){let o=this.accept.split(",").map(s=>s.trim().toLowerCase()).filter(Boolean),i=o.length===0||o.includes("*")||o.includes("*/*");o.length>0&&!i&&(t=t.filter(s=>{let a=(s.type||"").toLowerCase(),c=s.name.toLowerCase(),l=c.includes(".")?`.${c.split(".").pop()}`:"";return o.some(f=>{if(f.startsWith("."))return l===f;if(f.endsWith("/*")){let h=f.slice(0,-1);return a.startsWith(h)}return a===f})}))}return this.multiple||(t=t.slice(0,1)),t}render(){let e=this._dragCounter>0&&!this.disabled;return y`
      <div
        class="content"
        @dragenter=${this._handleDragEnter}
        @dragover=${this._handleDragOver}
        @dragleave=${this._handleDragLeave}
        @drop=${this._handleDrop}
      >
        <slot></slot>
      </div>
      <div
        part="overlay"
        class="overlay"
        aria-hidden=${e?"false":"true"}
        role="status"
      >
        <span part="icon" class="overlay__icon" aria-hidden="true">${this._plusSvg}</span>
        <span part="label" class="overlay__label"
          >${this.label??this._localize.term("dropZone.label")}</span
        >
      </div>
    `}};Xo.styles=[ya];var at=Xo;Vt([m({type:Boolean,reflect:!0})],at.prototype,"disabled");Vt([m({type:String})],at.prototype,"label");Vt([m({type:String})],at.prototype,"accept");Vt([m({type:Boolean})],at.prototype,"multiple");Vt([m({type:String,attribute:"overlay-inset"})],at.prototype,"overlayInset");customElements.get("loquix-drop-zone")||customElements.define("loquix-drop-zone",at);var wa=P`
  :host {
    display: block;
    width: 100%;
  }

  :host([disabled]) {
    opacity: 0.6;
  }

  .composer {
    display: flex;
    flex-direction: column;
    gap: var(--loquix-composer-gap, 8px);
    padding: var(--loquix-composer-padding, 12px 16px);
    background: var(--loquix-composer-bg, var(--loquix-surface-color, #ffffff));
    border-top: 1px solid var(--loquix-composer-border-color, var(--loquix-border-color, #e2e8f0));
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  /* Hide empty toolbars to avoid phantom spacing.
     Note: only hide the toolbar itself when empty, NOT slotted children —
     components like attachment-panel render content in shadow DOM and
     appear :empty to CSS even when they have visible content. */
  .toolbar:empty {
    display: none;
  }

  .input-row {
    display: flex;
    align-items: flex-start;
    gap: 8px;
  }

  .input-row ::slotted(*),
  .input-row loquix-prompt-input {
    flex: 1;
    min-width: 0;
  }

  .send-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    box-sizing: border-box;
    width: 43px;
    height: 43px;
    border: none;
    border-radius: 50%;
    cursor: pointer;
    background: var(--loquix-send-button-bg, var(--loquix-ai-color, #7c3aed));
    color: var(--loquix-send-button-color, #ffffff);
    transition:
      opacity var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      transform var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1)),
      background var(--loquix-transition-duration, 200ms)
        var(--loquix-transition-easing, cubic-bezier(0.4, 0, 0.2, 1));
  }

  .send-button:hover:not(:disabled) {
    opacity: 0.85;
    transform: scale(1.05);
  }

  .send-button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .send-button--stop {
    background: var(--loquix-gen-stop-bg, var(--loquix-error-color, #dc2626));
  }

  .send-button svg {
    width: 18px;
    height: 18px;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }

  .send-button--stop svg {
    fill: currentColor;
    stroke: none;
  }

  /* === Contained variant (Claude/ChatGPT style) === */

  .composer--contained {
    border-top: none;
    padding: var(--loquix-composer-padding, 12px 16px);
  }

  .composer--contained .container {
    display: flex;
    flex-direction: column;
    border: 1px solid
      var(--loquix-composer-container-border-color, var(--loquix-border-color, #e2e8f0));
    border-radius: var(--loquix-composer-container-border-radius, 16px);
    background: var(--loquix-composer-container-bg, var(--loquix-surface-color, #ffffff));
    overflow: hidden;
    transition:
      border-color 0.15s ease,
      box-shadow 0.15s ease;
  }

  .composer--contained .container:focus-within {
    border-color: var(
      --loquix-composer-container-focus-border-color,
      var(--loquix-ai-color, #7c3aed)
    );
    box-shadow: 0 0 0 2px var(--loquix-input-focus-ring-color, rgba(124, 58, 237, 0.1));
  }

  .composer--contained .container__input {
    padding: 0;
  }

  /* Strip prompt-input borders inside container */
  .composer--contained .container__input loquix-prompt-input {
    --loquix-input-border-color: transparent;
    --loquix-input-focus-border-color: transparent;
    --loquix-input-focus-ring-color: transparent;
    --loquix-input-bg: transparent;
    --loquix-input-border-radius: 0;
  }

  .composer--contained .container__input ::slotted(*) {
    --loquix-input-border-color: transparent;
    --loquix-input-focus-border-color: transparent;
    --loquix-input-focus-ring-color: transparent;
    --loquix-input-bg: transparent;
    --loquix-input-border-radius: 0;
  }

  .actions-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--loquix-actions-bar-padding, 6px 8px);
    gap: 8px;
  }

  .actions-bar__left {
    display: flex;
    align-items: center;
    gap: 4px;
    flex: 1;
    min-width: 0;
  }

  .actions-bar__right {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }

  /* Smaller send button in contained variant */
  .composer--contained .send-button {
    width: 32px;
    height: 32px;
  }

  .composer--contained .send-button svg {
    width: 16px;
    height: 16px;
  }
`,Aa=Object.defineProperty,Ge=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&Aa(e,t,i),i},Qo=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.variant="contained",this.disabled=!1,this.submitDisabled=!1,this.streaming=!1,this.maxLength=0,this._hasContent=!1,this._inputValue="",this._boundHandlePasteFiles=this._handlePasteFiles.bind(this)}connectedCallback(){super.connectedCallback(),this.addEventListener("loquix-paste-files",this._boundHandlePasteFiles)}disconnectedCallback(){super.disconnectedCallback(),this.removeEventListener("loquix-paste-files",this._boundHandlePasteFiles)}_handlePasteFiles(e){let t=this.querySelectorAll("loquix-attachment-panel");for(let o of t)if("addFiles"in o&&typeof o.addFiles=="function"){o.addFiles(e.detail.files),e.stopPropagation();return}}_handleDrop(e){let t=this.querySelectorAll("loquix-attachment-panel");for(let o of t)if("addFiles"in o&&typeof o.addFiles=="function"){o.addFiles(e.detail.files),e.stopPropagation();return}}_handleInputChange(e){let t=e.detail.value;this._inputValue=t,this._hasContent=t.trim().length>0}_handleSubmitFromInput(e){if(this.submitDisabled){e.stopPropagation();return}this._inputValue="",this._hasContent=!1}_handleSendClick(){let e=this._inputValue.trim();!e||this.submitDisabled||(this.dispatchEvent(D("loquix-submit",{content:e})),this._inputValue="",this._hasContent=!1)}_handleStopClick(){this.dispatchEvent(D("loquix-stop",{}))}_renderSendButton(){return y`
      <button
        part="send-button"
        class="send-button"
        aria-label=${this._localize.term("chatComposer.sendLabel")}
        ?disabled=${!this._hasContent||this.disabled||this.submitDisabled}
        @click=${this._handleSendClick}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <line x1="22" y1="2" x2="11" y2="13"></line>
          <polygon points="22 2 15 22 11 13 2 9 22 2"></polygon>
        </svg>
      </button>
    `}_renderStopButton(){return y`
      <button
        part="send-button"
        class="send-button send-button--stop"
        aria-label=${this._localize.term("chatComposer.stopLabel")}
        @click=${this._handleStopClick}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <rect x="6" y="6" width="12" height="12" rx="2" ry="2"></rect>
        </svg>
      </button>
    `}_renderDefaultLayout(){return y`
      <loquix-drop-zone ?disabled=${this.disabled} @loquix-drop=${this._handleDrop}>
        <div part="composer" class="composer">
          <div part="toolbar" class="toolbar toolbar--top">
            <slot name="toolbar-top"></slot>
          </div>

          <div class="input-row">
            <slot name="input">
              <loquix-prompt-input
                .value=${this._inputValue}
                placeholder=${this.placeholder??this._localize.term("chatComposer.placeholder")}
                ?disabled=${this.disabled}
                auto-resize
                submit-on-enter
                @loquix-change=${this._handleInputChange}
                @loquix-submit=${this._handleSubmitFromInput}
              ></loquix-prompt-input>
            </slot>

            ${this.streaming?this._renderStopButton():this._renderSendButton()}
          </div>

          <slot name="suggestions"></slot>

          <div part="toolbar" class="toolbar toolbar--bottom">
            <slot name="toolbar-bottom"></slot>
          </div>

          <slot name="footer"></slot>
        </div>
      </loquix-drop-zone>
    `}_renderContainedLayout(){return y`
      <loquix-drop-zone ?disabled=${this.disabled} @loquix-drop=${this._handleDrop}>
        <div part="composer" class="composer composer--contained">
          <div part="toolbar" class="toolbar toolbar--top">
            <slot name="toolbar-top"></slot>
          </div>

          <div part="container" class="container">
            <div class="container__input">
              <slot name="input">
                <loquix-prompt-input
                  .value=${this._inputValue}
                  placeholder=${this.placeholder??this._localize.term("chatComposer.placeholder")}
                  ?disabled=${this.disabled}
                  variant="panel"
                  auto-resize
                  submit-on-enter
                  @loquix-change=${this._handleInputChange}
                  @loquix-submit=${this._handleSubmitFromInput}
                ></loquix-prompt-input>
              </slot>
            </div>

            <div part="actions-bar" class="actions-bar">
              <div class="actions-bar__left">
                <slot name="actions-left"></slot>
              </div>
              <div class="actions-bar__right">
                <slot name="actions-right"></slot>
                ${this.streaming?this._renderStopButton():this._renderSendButton()}
              </div>
            </div>
          </div>

          <slot name="suggestions"></slot>

          <div part="toolbar" class="toolbar toolbar--bottom">
            <slot name="toolbar-bottom"></slot>
          </div>

          <slot name="footer"></slot>
        </div>
      </loquix-drop-zone>
    `}render(){return this.variant==="contained"?this._renderContainedLayout():this._renderDefaultLayout()}};Qo.styles=[wa];var Ae=Qo;Ge([m({type:String,reflect:!0})],Ae.prototype,"variant");Ge([m({type:String})],Ae.prototype,"placeholder");Ge([m({type:Boolean,reflect:!0})],Ae.prototype,"disabled");Ge([m({type:Boolean,reflect:!0,attribute:"submit-disabled"})],Ae.prototype,"submitDisabled");Ge([m({type:Boolean,reflect:!0})],Ae.prototype,"streaming");Ge([m({type:Number,attribute:"max-length"})],Ae.prototype,"maxLength");Ge([pe()],Ae.prototype,"_hasContent");Ge([pe()],Ae.prototype,"_inputValue");customElements.get("loquix-chat-composer")||customElements.define("loquix-chat-composer",Ae);var Sa=P`
  :host {
    display: block;
    font-family: var(--loquix-font-family);
  }

  .container {
    background: var(--loquix-tool-bg);
    border: 1px solid var(--loquix-border-color);
    border-radius: 10px;
    overflow: hidden;
    transition: border-color 200ms;
  }
  :host([status='running']) .container {
    border-color: color-mix(in srgb, var(--loquix-streaming-color) 35%, transparent);
  }
  :host([status='error']) .container {
    border-color: color-mix(in srgb, var(--loquix-error-color) 35%, transparent);
  }

  .header {
    appearance: none;
    border: 0;
    background: transparent;
    width: 100%;
    padding: 10px 12px;
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 10px;
    align-items: center;
    cursor: pointer;
    color: var(--loquix-text-color);
    font: inherit;
    text-align: left;
  }
  :host([compact]) .header {
    padding: 6px 10px;
  }
  .header:hover {
    background: var(--loquix-overlay-subtle);
  }
  .header:focus-visible {
    outline: 2px solid var(--loquix-focus-color, var(--loquix-ai-color));
    outline-offset: -2px;
  }

  .icon-wrap {
    width: 26px;
    height: 26px;
    border-radius: 6px;
    background: var(--loquix-overlay-subtle);
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--loquix-text-secondary-color);
  }
  :host([status='running']) .icon-wrap {
    background: var(--loquix-ai-color-subtle);
  }
  :host([status='error']) .icon-wrap {
    background: var(--loquix-tool-error-bg);
    color: var(--loquix-error-color);
  }
  .icon-wrap svg {
    width: 14px;
    height: 14px;
  }

  .name-wrap {
    display: flex;
    align-items: baseline;
    gap: 8px;
    min-width: 0;
  }
  .name-text {
    font-family: var(--loquix-code-font-family);
    font-size: 13px;
    font-weight: 600;
    color: var(--loquix-text-color);
    white-space: nowrap;
  }
  .arg-summary {
    display: flex;
    align-items: baseline;
    gap: 8px;
    min-width: 0;
    overflow: hidden;
    font-size: 12px;
    color: var(--loquix-text-secondary-color);
    font-family: var(--loquix-code-font-family);
  }
  .arg {
    display: inline-flex;
    gap: 3px;
    min-width: 0;
  }
  .arg-key {
    color: var(--loquix-text-secondary-color);
  }
  .arg-val {
    color: var(--loquix-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 200px;
  }
  .arg-more {
    font-size: 11px;
    opacity: 0.7;
  }

  .right {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }
  .duration {
    font-size: 11.5px;
    color: var(--loquix-text-secondary-color);
    font-variant-numeric: tabular-nums;
  }

  .status {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 7px;
    border-radius: 999px;
    letter-spacing: 0.02em;
  }
  .status--pending {
    color: var(--loquix-text-secondary-color);
    background: var(--loquix-overlay-subtle);
  }
  .status--running {
    color: var(--loquix-streaming-color);
    background: var(--loquix-ai-color-subtle);
  }
  .status--success {
    color: var(--loquix-success-color);
    background: var(--loquix-tool-success-bg);
  }
  .status--error {
    color: var(--loquix-error-color);
    background: var(--loquix-tool-error-bg);
  }

  .chevron {
    display: flex;
    transition: transform 200ms var(--loquix-transition-easing);
    opacity: 0.6;
  }
  .chevron.is-open {
    transform: rotate(180deg);
  }

  .body {
    padding: 0 12px 12px 12px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    border-top: 1px solid var(--loquix-border-color);
    margin-top: -1px;
  }
  /* Author 'display' overrides UA [hidden] { display: none } — re-assert it. */
  .body[hidden] {
    display: none;
  }
  .section {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding-top: 10px;
  }
  .section-label {
    font-size: 10.5px;
    font-weight: 600;
    letter-spacing: 0.06em;
    color: var(--loquix-text-secondary-color);
    text-transform: uppercase;
  }
  .section-label--error {
    color: var(--loquix-error-color);
  }
  pre.code {
    font-family: var(--loquix-code-font-family);
    font-size: 12px;
    line-height: 1.5;
    background: var(--loquix-surface-secondary-bg);
    border: 1px solid var(--loquix-border-color);
    border-radius: 6px;
    padding: 8px 10px;
    margin: 0;
    white-space: pre-wrap;
    word-break: break-word;
    color: var(--loquix-text-color);
    max-height: 280px;
    overflow: auto;
  }
  pre.code--result {
    background: var(--loquix-tool-result-bg);
    border-color: var(--loquix-tool-result-border);
  }
  pre.code--error {
    background: var(--loquix-tool-error-bg);
    border-color: var(--loquix-tool-error-border);
    color: var(--loquix-error-color);
  }

  .spinner {
    animation: lq-spin 0.9s linear infinite;
  }
  @keyframes lq-spin {
    to {
      transform: rotate(360deg);
    }
  }
`,Ea=Object.defineProperty,Se=(r,e,t,o)=>{for(var i=void 0,s=r.length-1,a;s>=0;s--)(a=r[s])&&(i=a(e,t,i)||i);return i&&Ea(e,t,i),i},Jo={pending:"toolCall.statusQueued",running:"toolCall.statusRunning",success:"toolCall.statusDone",error:"toolCall.statusFailed"},Ta=je`
  <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path
      d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"
      stroke="currentColor"
      stroke-width="1.5"
      fill="none"
      stroke-linejoin="round"
    />
  </svg>
`,Ca=je`
  <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" class="spinner">
    <circle
      cx="12"
      cy="12"
      r="9"
      stroke="currentColor"
      stroke-width="2.5"
      fill="none"
      stroke-dasharray="42 18"
      stroke-linecap="round"
    />
  </svg>
`,qa=je`
  <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path
      d="M5 12l5 5L20 7"
      stroke="currentColor"
      stroke-width="2.5"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
  </svg>
`,$a=je`
  <svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
  </svg>
`,La=je`
  <svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true">
    <path
      d="M6 9l6 6 6-6"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      fill="none"
    />
  </svg>
`;function Ra(r){try{return JSON.stringify(r,null,2)??""}catch{return"[unserializable]"}}function za(r){if(typeof r=="string")return r.length>28?`"${r.slice(0,28)}\u2026"`:JSON.stringify(r);try{return JSON.stringify(r)??String(r)}catch{return String(r)}}function Pa(r){return r<1e3?`${Math.round(r)}ms`:`${(r/1e3).toFixed(1)}s`}var en=class extends R{constructor(){super(...arguments),this._localize=new U(this),this.name="",this.status="pending",this.defaultOpen=!1,this.compact=!1,this._open=!1,this._userToggled=!1,this._onToggle=()=>{this._open=!this._open,this._userToggled=!0,this.dispatchEvent(D("loquix-tool-call-toggle",{name:this.name,...this.toolId?{toolId:this.toolId}:{},open:this._open}))}}willUpdate(e){if(!this.hasUpdated){this._open=this.defaultOpen||this.status==="running"||this.status==="error";return}if(e.has("defaultOpen")){this._userToggled=!1,this._open=this.defaultOpen;return}this._userToggled||e.has("status")&&(this._open=this.status==="running"||this.status==="error")}_renderIcon(){return this.status==="running"?Ca:Ta}_renderArgSummary(){if(!this.args||this.status==="pending")return S;let e=Object.entries(this.args),t=e.slice(0,2),o=e.length-t.length;return y`<span part="arg-summary" class="arg-summary">
      ${t.map(([i,s])=>y`<span class="arg"
            ><span class="arg-key">${i}:</span
            ><span class="arg-val">${za(s)}</span></span
          >`)}
      ${o>0?y`<span class="arg-more">+${o}</span>`:S}
    </span>`}render(){let e=Jo[this.status]??Jo.pending,t=this._localize.term(e),o=this._open?this._localize.term("toolCall.collapseLabel"):this._localize.term("toolCall.expandLabel");return y`
      <div part="container" class="container">
        <button
          part="header"
          class="header"
          type="button"
          aria-expanded=${this._open?"true":"false"}
          aria-label=${o}
          @click=${this._onToggle}
        >
          <span part="icon" class="icon-wrap">${this._renderIcon()}</span>
          <span part="name" class="name-wrap">
            <span class="name-text">${this.name}</span>
            ${this._renderArgSummary()}
          </span>
          <span class="right">
            ${this.status==="success"&&typeof this.duration=="number"&&Number.isFinite(this.duration)?y`<span class="duration">${Pa(this.duration)}</span>`:S}
            <span
              part="status"
              class="status status--${this.status}"
              role=${this.status==="running"?"status":S}
            >
              ${this.status==="success"?qa:S}
              ${this.status==="error"?$a:S} ${t}
            </span>
            <span part="chevron" class="chevron ${this._open?"is-open":""}">${La}</span>
          </span>
        </button>

        <div part="body" class="body" ?hidden=${!this._open}>
          ${this.args?y`<div part="args" class="section">
                <div class="section-label">${this._localize.term("toolCall.argumentsLabel")}</div>
                <pre class="code"><code>${Ra(this.args)}</code></pre>
              </div>`:S}
          ${this.status==="success"&&this.result?y`<div part="result" class="section">
                <div class="section-label">${this._localize.term("toolCall.resultLabel")}</div>
                <pre class="code code--result"><code>${this.result}</code></pre>
              </div>`:S}
          ${this.status==="error"&&this.error?y`<div part="error" class="section">
                <div class="section-label section-label--error">
                  ${this._localize.term("toolCall.errorLabel")}
                </div>
                <pre class="code code--error"><code>${this.error}</code></pre>
              </div>`:S}
        </div>
      </div>
    `}};en.styles=[Sa];var de=en;Se([m({type:String})],de.prototype,"name");Se([m({type:String,attribute:"tool-id",reflect:!0})],de.prototype,"toolId");Se([m({type:String,reflect:!0})],de.prototype,"status");Se([m({attribute:!1})],de.prototype,"args");Se([m({type:String})],de.prototype,"result");Se([m({type:String})],de.prototype,"error");Se([m({type:Number})],de.prototype,"duration");Se([m({type:Boolean,attribute:"default-open"})],de.prototype,"defaultOpen");Se([m({type:Boolean,reflect:!0})],de.prototype,"compact");Se([pe()],de.prototype,"_open");customElements.get("loquix-tool-call")||customElements.define("loquix-tool-call",de);function Ia(r,e){this.v=r,this.k=e}function tn(r,e){(e==null||e>r.length)&&(e=r.length);for(var t=0,o=Array(e);t<e;t++)o[t]=r[t];return o}function Oa(r,e){var t=r==null?null:typeof Symbol<"u"&&r[Symbol.iterator]||r["@@iterator"];if(Array.isArray(r)&&(t==null||t===(typeof Symbol<"u"&&[][Symbol.iterator])||t===[]["@@iterator"]))return r;if(t!=null){var o,i,s,a,c=[],l=!0,f=!1;try{if(s=(t=t.call(r)).next,e===0){if(Object(t)!==t)return;l=!1}else for(;!(l=(o=s.call(t)).done)&&(c.push(o.value),c.length!==e);l=!0);}catch(h){f=!0,i=h}finally{try{if(!l&&t.return!=null&&(a=t.return(),Object(a)!==a))return}finally{if(f)throw i}}return c}}function Da(){throw new TypeError(`Invalid attempt to destructure non-iterable instance.
In order to be iterable, non-array objects must have a [Symbol.iterator]() method.`)}function Ma(r,e){return Oa(r,e)||Na(r,e)||Da()}function Na(r,e){if(r){if(typeof r=="string")return tn(r,e);var t={}.toString.call(r).slice(8,-1);return t==="Object"&&r.constructor&&(t=r.constructor.name),t==="Map"||t==="Set"?Array.from(r):t==="Arguments"||/^(?:Ui|I)nt(?:8|16|32)(?:Clamped)?Array$/.test(t)?tn(r,e):void 0}}function Tr(r){var e,t;function o(s,a){try{var c=r[s](a),l=c.value,f=l instanceof Ia;Promise.resolve(f?l.v:l).then(function(h){if(f){var b=s==="return"&&l.k?s:"next";if(!l.k||h.done)return o(b,h);h=r[b](h).value}i(!!c.done,h)},function(h){o("throw",h)})}catch(h){i(2,h)}}function i(s,a){s===2?e.reject(a):e.resolve({value:a,done:s}),(e=e.next)?o(e.key,e.arg):t=null}this._invoke=function(s,a){return new Promise(function(c,l){var f={key:s,arg:a,resolve:c,reject:l,next:null};t?t=t.next=f:(e=t=f,o(s,a))})},typeof r.return!="function"&&(this.return=void 0)}Tr.prototype[typeof Symbol=="function"&&Symbol.asyncIterator||"@@asyncIterator"]=function(){return this},Tr.prototype.next=function(r){return this._invoke("next",r)},Tr.prototype.throw=function(r){return this._invoke("throw",r)},Tr.prototype.return=function(r){return this._invoke("return",r)};var _n=Object.entries,Ba=Object.keys,rn=Object.setPrototypeOf,Fa=Object.isFrozen,vn=Object.getPrototypeOf,yn=Object.getOwnPropertyDescriptor,Y=Object.freeze,H=Object.seal,Ze=Object.create,kn=typeof Reflect<"u"&&Reflect,qr=kn.apply,Li=kn.construct;Y||(Y=function(e){return e});H||(H=function(e){return e});qr||(qr=function(e,t){for(var o=arguments.length,i=new Array(o>2?o-2:0),s=2;s<o;s++)i[s-2]=arguments[s];return e.apply(t,i)});Li||(Li=function(e){for(var t=arguments.length,o=new Array(t>1?t-1:0),i=1;i<t;i++)o[i-1]=arguments[i];return new e(...o)});var ae=N(Array.prototype.forEach),Ua=N(Array.prototype.lastIndexOf),on=N(Array.prototype.pop),Zt=N(Array.prototype.push),nn=N(Array.prototype.slice),Ha=N(Array.prototype.splice),At=Array.isArray,yi=Ri(Set),ki=N(Set.prototype.add),Yt=N(Set.prototype.has),ja=N(Set.prototype.delete),Wa=Ri(Map),sn=N(Map.prototype.get),an=N(Map.prototype.set),Ie=N(String.prototype.toLowerCase),wi=N(String.prototype.toString),Ga=N(String.prototype.match),Kt=N(String.prototype.replace),Ai=N(String.prototype.indexOf),Va=N(String.prototype.trim),Za=N(Number.prototype.toString),Ya=N(Boolean.prototype.toString),ln=typeof BigInt>"u"?null:N(BigInt.prototype.toString),cn=typeof Symbol>"u"?null:N(Symbol.prototype.toString),oe=N(Object.prototype.hasOwnProperty),Xt=N(Object.prototype.toString),Ka=RegExp.prototype.test,V=function(e,t){return e instanceof RegExp&&(e.lastIndex=0),qr(Ka,e,[t])},Ee=Ri(TypeError);function N(r){return function(e){for(var t=arguments.length,o=new Array(t>1?t-1:0),i=1;i<t;i++)o[i-1]=arguments[i];return qr(r,e,o)}}function Ri(r){return function(){for(var e=arguments.length,t=new Array(e),o=0;o<e;o++)t[o]=arguments[o];return Li(r,t)}}function q(r,e){let t=arguments.length>2&&arguments[2]!==void 0?arguments[2]:Ie;if(rn&&rn(r,null),!At(e))return r;let o=e.length;for(;o--;){let i=e[o];if(typeof i=="string"){let s=t(i);s!==i&&(Fa(e)||(e[o]=s),i=s)}r[i]=!0}return r}function Xa(r){for(let e=0;e<r.length;e++)oe(r,e)||(r[e]=null);return r}function $r(r){let e=Ze(null);for(let o of _n(r)){var t=Ma(o,2);let i=t[0],s=t[1];oe(r,i)&&(At(s)?e[i]=Xa(s):s&&typeof s=="object"&&s.constructor===Object?e[i]=$r(s):e[i]=s)}return e}function Qt(r){let e=Ze(null),t=Ba(r),o=t.length;for(;o--;)e[t[o]]=r[t[o]];return e}function Qa(r){switch(typeof r){case"string":return r;case"number":return Za(r);case"boolean":return Ya(r);case"bigint":return ln?ln(r):"0";case"symbol":return cn?cn(r):"Symbol()";case"undefined":return Xt(r);case"function":case"object":{if(r===null)return Xt(r);let e=r,t=fe(e,"toString");if(typeof t=="function"){let o=t(e);return typeof o=="string"?o:Xt(o)}return Xt(r)}default:return Xt(r)}}function fe(r,e){for(;r!==null;){let o=yn(r,e);if(o){if(o.get)return N(o.get);if(typeof o.value=="function")return N(o.value)}r=vn(r)}function t(){return null}return t}function Ja(r,e){for(;r!==null;){let t=yn(r,e);if(t)return t.get?N(t.get):null;r=vn(r)}return null}function el(r){if(!r)return!1;try{return V(r,""),!0}catch{return!1}}var un=Y(["a","abbr","acronym","address","area","article","aside","audio","b","bdi","bdo","big","blink","blockquote","body","br","button","canvas","caption","center","cite","code","col","colgroup","content","data","datalist","dd","decorator","del","details","dfn","dialog","dir","div","dl","dt","element","em","fieldset","figcaption","figure","font","footer","form","h1","h2","h3","h4","h5","h6","head","header","hgroup","hr","html","i","img","input","ins","kbd","label","legend","li","main","map","mark","marquee","menu","menuitem","meter","nav","nobr","ol","optgroup","option","output","p","picture","pre","progress","q","rp","rt","ruby","s","samp","search","section","select","shadow","slot","small","source","spacer","span","strike","strong","style","sub","summary","sup","table","tbody","td","template","textarea","tfoot","th","thead","time","tr","track","tt","u","ul","var","video","wbr"]),Si=Y(["svg","a","altglyph","altglyphdef","altglyphitem","animatecolor","animatemotion","animatetransform","circle","clippath","defs","desc","ellipse","filter","font","g","glyph","glyphref","hkern","image","line","lineargradient","marker","mask","metadata","mpath","path","pattern","polygon","polyline","radialgradient","rect","stop","style","switch","symbol","text","textpath","title","tref","tspan","view","vkern"]),Ei=Y(["feBlend","feColorMatrix","feComponentTransfer","feComposite","feConvolveMatrix","feDiffuseLighting","feDisplacementMap","feDistantLight","feDropShadow","feFlood","feFuncA","feFuncB","feFuncG","feFuncR","feGaussianBlur","feImage","feMerge","feMergeNode","feMorphology","feOffset","fePointLight","feSpecularLighting","feSpotLight","feTile","feTurbulence"]),tl=Y(["animate","color-profile","cursor","discard","font-face","font-face-format","font-face-name","font-face-src","font-face-uri","foreignobject","hatch","hatchpath","mesh","meshgradient","meshpatch","meshrow","missing-glyph","script","set","solidcolor","unknown","use"]),Ti=Y(["math","menclose","merror","mfenced","mfrac","mglyph","mi","mlabeledtr","mmultiscripts","mn","mo","mover","mpadded","mphantom","mroot","mrow","ms","mspace","msqrt","mstyle","msub","msup","msubsup","mtable","mtd","mtext","mtr","munder","munderover","mprescripts"]),rl=Y(["maction","maligngroup","malignmark","mlongdiv","mscarries","mscarry","msgroup","mstack","msline","msrow","semantics","annotation","annotation-xml","mprescripts","none"]),pn=Y(["#text"]),hn=Y(["accept","action","align","alt","autocapitalize","autocomplete","autopictureinpicture","autoplay","background","bgcolor","border","capture","cellpadding","cellspacing","checked","cite","class","clear","color","cols","colspan","command","commandfor","controls","controlslist","coords","crossorigin","datetime","decoding","default","dir","disabled","disablepictureinpicture","disableremoteplayback","download","draggable","enctype","enterkeyhint","exportparts","face","for","headers","height","hidden","high","href","hreflang","id","inert","inputmode","integrity","ismap","kind","label","lang","list","loading","loop","low","max","maxlength","media","method","min","minlength","multiple","muted","name","nonce","noshade","novalidate","nowrap","open","optimum","part","pattern","placeholder","playsinline","popover","popovertarget","popovertargetaction","poster","preload","pubdate","radiogroup","readonly","rel","required","rev","reversed","role","rows","rowspan","spellcheck","scope","selected","shape","size","sizes","slot","span","srclang","start","src","srcset","step","style","summary","tabindex","title","translate","type","usemap","valign","value","width","wrap","xmlns"]),Ci=Y(["accent-height","accumulate","additive","alignment-baseline","amplitude","ascent","attributename","attributetype","azimuth","basefrequency","baseline-shift","begin","bias","by","class","clip","clippathunits","clip-path","clip-rule","color","color-interpolation","color-interpolation-filters","color-profile","color-rendering","cx","cy","d","dx","dy","diffuseconstant","direction","display","divisor","dominant-baseline","dur","edgemode","elevation","end","exponent","fill","fill-opacity","fill-rule","filter","filterunits","flood-color","flood-opacity","font-family","font-size","font-size-adjust","font-stretch","font-style","font-variant","font-weight","fx","fy","g1","g2","glyph-name","glyphref","gradientunits","gradienttransform","height","href","id","image-rendering","in","in2","intercept","k","k1","k2","k3","k4","kerning","keypoints","keysplines","keytimes","lang","lengthadjust","letter-spacing","kernelmatrix","kernelunitlength","lighting-color","local","marker-end","marker-mid","marker-start","markerheight","markerunits","markerwidth","maskcontentunits","maskunits","max","mask","mask-type","media","method","mode","min","name","numoctaves","offset","operator","opacity","order","orient","orientation","origin","overflow","paint-order","path","pathlength","patterncontentunits","patterntransform","patternunits","pointer-events","points","preservealpha","preserveaspectratio","primitiveunits","r","rx","ry","radius","refx","refy","repeatcount","repeatdur","restart","result","rotate","scale","seed","shape-rendering","slope","specularconstant","specularexponent","spreadmethod","startoffset","stddeviation","stitchtiles","stop-color","stop-opacity","stroke-dasharray","stroke-dashoffset","stroke-linecap","stroke-linejoin","stroke-miterlimit","stroke-opacity","stroke","stroke-width","style","surfacescale","systemlanguage","tabindex","tablevalues","targetx","targety","transform","transform-origin","text-anchor","text-decoration","text-orientation","text-rendering","textlength","type","u1","u2","unicode","values","vector-effect","viewbox","visibility","version","vert-adv-y","vert-origin-x","vert-origin-y","width","word-spacing","wrap","writing-mode","xchannelselector","ychannelselector","x","x1","x2","xmlns","y","y1","y2","z","zoomandpan"]),dn=Y(["accent","accentunder","align","bevelled","close","columnalign","columnlines","columnspacing","columnspan","denomalign","depth","dir","display","displaystyle","encoding","fence","frame","height","href","id","largeop","length","linethickness","lquote","lspace","mathbackground","mathcolor","mathsize","mathvariant","maxsize","minsize","movablelimits","notation","numalign","open","rowalign","rowlines","rowspacing","rowspan","rspace","rquote","scriptlevel","scriptminsize","scriptsizemultiplier","selection","separator","separators","stretchy","subscriptshift","supscriptshift","symmetric","voffset","width","xmlns"]),Cr=Y(["xlink:href","xml:id","xlink:title","xml:space","xmlns:xlink"]),il=H(/{{[\w\W]*|^[\w\W]*}}/g),ol=H(/<%[\w\W]*|^[\w\W]*%>/g),nl=H(/\${[\w\W]*/g),fn=H(/{{|}}|\${|<%|%>/),sl=H(/[^\t\n\f\r ]/),gn=H(/\u0000/g),al=H(/^data-[\-\w.\u00B7-\uFFFF]+$/),ll=H(/^aria-[\-\w]+$/),mn=H(/^(?:(?:(?:f|ht)tps?|mailto|tel|callto|sms|cid|xmpp|matrix):|[^a-z]|[a-z+.\-]+(?:[^a-z+.\-:]|$))/i),cl=H(/^(?:\w+script|data):/i),ul=H(/[\u0000-\u0020\u00A0\u1680\u180E\u2000-\u2029\u205F\u3000]/g),pl=H(/^html$/i),hl=H(/^[a-z][.\w]*(-[.\w]+)+$/i),qi=H(/<[/\w!]/g),dl=H(/<[/\w]/g),fl=H(/<[/\w]|^-?>|--!?>|<!-$/g),gl=H(/<\/no(script|embed|frames)/i),bn=H(/\/>/i),ml=H(/((--!?|])>)|<\/(style|script|title|xmp|textarea|noscript|iframe|noembed|noframes)/i),bl=H(/^[\r\n\t ]+/),M={element:1,text:3,processingInstruction:7,comment:8,document:9,documentFragment:11},xl=Y(q({},["style","script","xmp","iframe","noembed","noframes","plaintext","noscript"])),_l=Y(q({},["textarea","title"])),vl=Y(q({},["area","base","basefont","bgsound","br","col","embed","frame","hr","img","input","keygen","link","meta","param","source","track","wbr"])),yl=function(){return typeof window>"u"?null:window},kl=function(e,t){if(typeof e!="object"||typeof e.createPolicy!="function")return null;let o=null,i="data-tt-policy-suffix";t&&t.hasAttribute(i)&&(o=t.getAttribute(i));let s="dompurify"+(o?"#"+o:"");try{return e.createPolicy(s,{createHTML(a){return a},createScriptURL(a){return a}})}catch{return console.warn("TrustedTypes policy "+s+" could not be created."),null}},xn=function(){return{afterSanitizeAttributes:[],afterSanitizeElements:[],afterSanitizeShadowDOM:[],beforeSanitizeAttributes:[],beforeSanitizeElements:[],beforeSanitizeShadowDOM:[],uponSanitizeAttribute:[],uponSanitizeElement:[],uponSanitizeShadowNode:[]}},Ve=function(e,t,o,i){return oe(e,t)&&At(e[t])?q(i.base?Qt(i.base):{},e[t],i.transform):o},$i=function(e,t,o){let i=oe(e,t)?e[t]:void 0;return i&&typeof i=="object"?$r(i):o};function wn(){let r=arguments.length>0&&arguments[0]!==void 0?arguments[0]:yl(),e=g=>wn(g);if(e.version="3.5.1",e.removed=[],!r||!r.document||r.document.nodeType!==M.document||!r.Element)return e.isSupported=!1,e;let t=r.document,o=t,i=o.currentScript,s=r.HTMLTemplateElement,a=r.Node,c=r.Element,l=r.NodeFilter,f=r.DOMParser,h=r.MutationObserver,b=r.trustedTypes,_=c.prototype,x=fe(_,"remove"),T=fe(_,"removeChild"),z=fe(_,"removeAttributeNode"),j=fe(_,"nextSibling"),E=fe(_,"childNodes"),C=fe(_,"parentNode"),Q=fe(_,"shadowRoot"),L=fe(_,"attributes"),ne=a&&a.prototype?fe(a.prototype,"nodeType"):null,ue=a&&a.prototype?fe(a.prototype,"nodeName"):null,De=a&&a.prototype?fe(a.prototype,"ownerDocument"):null,Z=function(n){return ne?ne(n):n.nodeType},J=function(n){return ue?ue(n):n.nodeName},Me=Ja(_,"namespaceURI"),Ce=function(n){return Me?Me(n):n.namespaceURI},dt=function(n){return Z(n)===M.element?L(n):null};if(typeof s=="function"){let g=t.createElement("template");g.content&&g.content.ownerDocument&&(t=g.content.ownerDocument)}let te,K="",re,Tt=!1,qe=0,ce=function(){if(qe>0)throw Ee('A configured TRUSTED_TYPES_POLICY callback (createHTML or createScriptURL) must not call DOMPurify.sanitize, as that causes infinite recursion. Do not pass a policy whose callbacks wrap DOMPurify as TRUSTED_TYPES_POLICY; see the "DOMPurify and Trusted Types" section of the README.')},Ne=function(n){ce(),qe++;try{return te.createHTML(n)}finally{qe--}},Be=function(n){return te&&Hr?Ne(n):n},Or=function(n){ce(),qe++;try{return te.createScriptURL(n)}finally{qe--}},Zn=function(){return Tt||(re=kl(b,i),Tt=!0),re},nr=t,Dr=nr.implementation,Yn=nr.createNodeIterator,Kn=nr.createDocumentFragment,Xn=nr.getElementsByTagName,Qn=o.importNode,G=xn();e.isSupported=typeof _n=="function"&&typeof C=="function"&&Dr&&Dr.createHTMLDocument!==void 0;let Jn=il,es=ol,ts=nl,rs=al,is=ll,os=cl,ns=ul,ss=hl,Zi=mn,B=null,Mr=q({},[...un,...Si,...Ei,...Ti,...pn]),F=null,Nr=q({},[...hn,...Ci,...dn,...Cr]),xe=null,Ct=null,Yi=null,Fe=Object.seal(Ze(null,{tagCheck:{writable:!0,configurable:!1,enumerable:!0,value:null},attributeCheck:{writable:!0,configurable:!1,enumerable:!0,value:null}})),Ki=!0,Br=!0,Xi=!1,Fr=!0,$e=!1,Ke=!0,Xe=!1,sr=!1,ar=null,lr=null,Ur=!1,ft=!1,cr=!1,Hr=!1,Qi=!0,Ji=!1,eo="user-content-",jr=!0,Wr=!1,Le=null,Qe=null,gt=!1,Je=null,to=q({},["annotation-xml","audio","colgroup","desc","foreignobject","head","iframe","math","mi","mn","mo","ms","mtext","noembed","noframes","noscript","plaintext","script","selectedcontent","style","svg","template","thead","title","video","xmp"]),ro=null,io=q({},["audio","video","img","source","image","track"]),oo=null,no=q({},["alt","class","for","id","label","name","pattern","placeholder","role","summary","title","value","style","xmlns"]),ur="http://www.w3.org/1998/Math/MathML",pr="http://www.w3.org/2000/svg",ge="http://www.w3.org/1999/xhtml",mt=ge,Gr=!1,so=null,as=q({},[ur,pr,ge],wi),ls=Y(q({},["mi","mo","mn","ms","mtext"])),Vr=null,cs=Y(q({},["annotation-xml"])),Zr=null,us=Y(Ze(null)),ps=q({},["title","style","font","a","script"]),bt=null,hs=["application/xhtml+xml","text/html"],ds="text/html",W=null,qt=null,hr=null,fs=t.createElement("form"),ao=function(n){return n instanceof RegExp||n instanceof Function},dr=function(){let n=arguments.length>0&&arguments[0]!==void 0?arguments[0]:{};(!n||typeof n!="object")&&(n={}),n=$r(n),bt=hs.indexOf(n.PARSER_MEDIA_TYPE)===-1?ds:n.PARSER_MEDIA_TYPE,W=bt==="application/xhtml+xml"?wi:Ie,B=Ve(n,"ALLOWED_TAGS",Mr,{transform:W}),F=Ve(n,"ALLOWED_ATTR",Nr,{transform:W}),so=Ve(n,"ALLOWED_NAMESPACES",as,{transform:wi}),oo=Ve(n,"ADD_URI_SAFE_ATTR",no,{transform:W,base:no}),ro=Ve(n,"ADD_DATA_URI_TAGS",io,{transform:W,base:io}),Je=Ve(n,"FORBID_CONTENTS",to,{transform:W}),Ct=Ve(n,"FORBID_TAGS",Ze(null),{transform:W}),Yi=Ve(n,"FORBID_ATTR",Ze(null),{transform:W}),gt=oe(n,"USE_PROFILES")?n.USE_PROFILES&&typeof n.USE_PROFILES=="object"?$r(n.USE_PROFILES):n.USE_PROFILES:!1,Ki=n.ALLOW_ARIA_ATTR!==!1,Br=n.ALLOW_DATA_ATTR!==!1,Xi=n.ALLOW_UNKNOWN_PROTOCOLS||!1,Fr=n.ALLOW_SELF_CLOSE_IN_ATTR!==!1,$e=n.SAFE_FOR_TEMPLATES||!1,Ke=n.SAFE_FOR_XML!==!1,Xe=n.WHOLE_DOCUMENT||!1,ft=n.RETURN_DOM||!1,cr=n.RETURN_DOM_FRAGMENT||!1,Hr=n.RETURN_TRUSTED_TYPE||!1,Ur=n.FORCE_BODY||!1,Qi=n.SANITIZE_DOM!==!1,Ji=n.SANITIZE_NAMED_PROPS||!1,jr=n.KEEP_CONTENT!==!1,Wr=n.IN_PLACE||!1,Zi=el(n.ALLOWED_URI_REGEXP)?n.ALLOWED_URI_REGEXP:mn,mt=typeof n.NAMESPACE=="string"?n.NAMESPACE:ge,Vr=$i(n,"MATHML_TEXT_INTEGRATION_POINTS",ls),Zr=$i(n,"HTML_INTEGRATION_POINTS",cs);let u=$i(n,"CUSTOM_ELEMENT_HANDLING",us);if(xe=Ze(null),oe(u,"tagNameCheck")&&ao(u.tagNameCheck)&&(xe.tagNameCheck=u.tagNameCheck),oe(u,"attributeNameCheck")&&ao(u.attributeNameCheck)&&(xe.attributeNameCheck=u.attributeNameCheck),oe(u,"allowCustomizedBuiltInElements")&&typeof u.allowCustomizedBuiltInElements=="boolean"&&(xe.allowCustomizedBuiltInElements=u.allowCustomizedBuiltInElements),H(xe),$e&&(Br=!1),cr&&(ft=!0),gt&&((oe(n,"ALLOWED_TAGS")||oe(n,"ALLOWED_ATTR"))&&typeof console<"u"&&typeof console.warn=="function"&&console.warn("DOMPurify: USE_PROFILES overrides ALLOWED_TAGS and ALLOWED_ATTR. Do not use these options together."),B=q({},pn),F=Ze(null),gt.html===!0&&(q(B,un),q(F,hn)),gt.svg===!0&&(q(B,Si),q(F,Ci),q(F,Cr)),gt.svgFilters===!0&&(q(B,Ei),q(F,Ci),q(F,Cr)),gt.mathMl===!0&&(q(B,Ti),q(F,dn),q(F,Cr))),Fe.tagCheck=null,Fe.attributeCheck=null,oe(n,"ADD_TAGS")&&(typeof n.ADD_TAGS=="function"?Fe.tagCheck=n.ADD_TAGS:At(n.ADD_TAGS)&&(B===Mr&&(B=Qt(B)),q(B,n.ADD_TAGS,W))),oe(n,"ADD_ATTR")&&(typeof n.ADD_ATTR=="function"?Fe.attributeCheck=n.ADD_ATTR:At(n.ADD_ATTR)&&(F===Nr&&(F=Qt(F)),q(F,n.ADD_ATTR,W))),oe(n,"ADD_FORBID_CONTENTS")&&At(n.ADD_FORBID_CONTENTS)&&(Je===to&&(Je=Qt(Je)),q(Je,n.ADD_FORBID_CONTENTS,W)),jr&&(B["#text"]=!0),Xe&&q(B,["html","head","body"]),B.table&&(B.tbody=!0,delete Ct.tbody),n.TRUSTED_TYPES_POLICY){if(typeof n.TRUSTED_TYPES_POLICY.createHTML!="function")throw Ee('TRUSTED_TYPES_POLICY configuration option must provide a "createHTML" hook.');if(typeof n.TRUSTED_TYPES_POLICY.createScriptURL!="function")throw Ee('TRUSTED_TYPES_POLICY configuration option must provide a "createScriptURL" hook.');let p=te;te=n.TRUSTED_TYPES_POLICY;try{K=Ne("")}catch(d){throw te=p,d}}else n.TRUSTED_TYPES_POLICY===null?(te=void 0,K=""):(te===void 0&&(te=Zn()),te&&typeof K=="string"&&(K=Ne("")));qt=Y(n)},lo=q({},[...Si,...Ei,...tl]),co=q({},[...Ti,...rl]),gs=function(n,u,p){return u===ge?n==="svg":u===ur?n==="svg"&&(p==="annotation-xml"||Vr[p]):!!lo[n]},ms=function(n,u,p){return u===ge?n==="math":u===pr?n==="math"&&Zr[p]:!!co[n]},bs=function(n,u,p){return u===pr&&!Zr[p]||u===ur&&!Vr[p]?!1:!co[n]&&(ps[n]||!lo[n])},xs=function(n){let u=Ce(n),p=Ie(J(n)),d=C(n),v=mt,k="template";return d&&Z(d)===M.element&&(v=Ce(d),k=Ie(J(d))),so[u]?u===pr?gs(p,v,k):u===ur?ms(p,v,k):u===ge?bs(p,v,k):bt==="application/xhtml+xml":!1},Ue=function(n){Zt(e.removed,{element:n}),fo(n);try{C(n).removeChild(n)}catch{if(x(n),!C(n))throw Ee("a node selected for removal could not be detached from its tree and cannot be safely returned; refusing to sanitize in place")}},uo=function(n,u,p){try{z(n,u)}catch{try{n.removeAttribute(p)}catch{}}},_s=function(n){$t(n);let u=E(n);u&&ae(nn(u),p=>{try{T(n,p)}catch{}}),Z(n)===M.element&&Yr(n,!1)},xt=function(n,u,p){if(!p)try{p=u.getAttributeNode(n)}catch{p=null}if(Zt(e.removed,{attribute:p||null,from:u}),p)uo(u,p,n);else try{u.removeAttribute(n)}catch{}if(n==="is")if(ft||cr)try{Ue(u)}catch{}else try{u.setAttribute(n,"")}catch{}},Yr=function(n,u){let p=L(n);if(p)for(let d=p.length-1;d>=0;--d){let v=p[d],k=v&&v.name;typeof k=="string"&&!(u&&F[W(k)])&&uo(n,v,k)}},Kr=function(n,u){let p=arguments.length>2&&arguments[2]!==void 0?arguments[2]:!1,d=[n];for(;d.length>0;){let v=d.pop();if(u(v)===!1)continue;if(p&&Z(v)===M.element){let w=Q(v);_t(w)&&d.push(w)}let k=E(v);if(k)for(let w=k.length-1;w>=0;--w)d.push(k[w])}},$t=function(n){Kr(n,u=>{Z(u)===M.element&&Yr(u,!0)})},Xr=function(n){let u=[];return Kr(n,p=>{u.push(p)},!0),u},vs=function(n){let u=null;return h&&ae(n,p=>{Z(p)===M.element&&W(J(p))==="selectedcontent"&&(u=u||new h(()=>{}),u.observe(p,{childList:!0}))}),u},ys=function(n){ae(n.takeRecords(),u=>{ae(u.addedNodes,$t),ae(u.removedNodes,$t)}),n.disconnect()},ks=function(n,u){let p=yi();ae(Xr(n),d=>{Z(d)===M.element&&ki(p,d)}),ae(u,d=>{Z(d)===M.element&&!Yt(p,d)&&Yr(d,!0)})},po=function(n,u){let p=!1;return ae(e.removed,d=>{d.element&&(p=p||d.element===n,$t(d.element))}),ks(n,u),p},Qr=function(n,u){_s(n),po(n,u)},ho=8,ws=function(n,u){let p=Le,d=null,v=()=>(d||(d=yi(),ae(u,k=>{ki(d,k)})),d);for(let k=0;;k++){let w=Xr(n),O=[n],Re=!1;if(ae(w,ve=>{Z(ve)===M.documentFragment?Zt(O,ve):!Re&&!Yt(p,ve)&&(Re=Yt(v(),ve))}),!Re)return;if(k>=ho)throw Ee("the tree kept changing during in-place sanitization; refusing to return it");ae(O,(ve,ye)=>{As(ve,ye>0,n,v())})}},As=function(n,u,p,d){let v=fr(n),k;for(;k=v.nextNode();)!Yt(d,k)||Yt(Le,k)||(u&&_e(G.uponSanitizeShadowNode,k,null),ti(k,p))},Ss=function(n){if(!Le)return;ki(Le,n);let u=sn(Qe,n);if(u!==void 0){if(u>=ho)throw Ee("the tree kept changing during in-place sanitization; refusing to return it");an(Qe,n,u+1)}},fo=function(n){Le&&(ja(Le,n),sn(Qe,n)===void 0&&an(Qe,n,0))},go=function(n,u){return Ke?n==="patchsrc"?!0:n==="for"&&u!=="label"&&u!=="output":!1},Es=function(n){Ke&&Kr(n,u=>{let p=Z(u);if(p===M.processingInstruction||p===M.comment&&V(dl,u.data)){try{x(u)}catch{}return!1}if(p===M.element){let d=u,v=W(J(u));try{d.hasAttribute&&d.hasAttribute("patchsrc")&&d.removeAttribute("patchsrc"),d.hasAttribute&&d.hasAttribute("for")&&go("for",v)&&d.removeAttribute("for")}catch{}}return!0})},mo=function(n){let u=null,p=null;if(Ur)n="<remove></remove>"+n;else{let k=Ga(n,bl);p=k&&k[0]}bt==="application/xhtml+xml"&&mt===ge&&(n='<html xmlns="http://www.w3.org/1999/xhtml"><head></head><body>'+n+"</body></html>");let d=te?Ne(n):n;if(mt===ge)try{u=new f().parseFromString(d,bt)}catch{}if(!u||!u.documentElement){u=Dr.createDocument(mt,"template",null);try{u.documentElement.innerHTML=Gr?K:d}catch{}}let v=u.body||u.documentElement;return n&&p&&v.insertBefore(t.createTextNode(p),v.childNodes[0]||null),mt===ge?Xn.call(u,Xe?"html":"body")[0]:Xe?u.documentElement:v},fr=function(n){let u=arguments.length>1&&arguments[1]!==void 0?arguments[1]:!1,p=De?De(n):n.ownerDocument;return Yn.call(p||n,n,(u?0:l.SHOW_ELEMENT)|l.SHOW_COMMENT|l.SHOW_TEXT|l.SHOW_PROCESSING_INSTRUCTION|l.SHOW_CDATA_SECTION,null)},gr=function(n){return n=Kt(n,Jn," "),n=Kt(n,es," "),n=Kt(n,ts," "),n},Jr=function(n){var u;ei(n);let p=(u=n.querySelectorAll)===null||u===void 0?void 0:u.call(n,"template");p&&ae(p,d=>{_t(d.content)&&Jr(d.content)})},Ts="table,tbody,thead,tfoot,tr,colgroup",Cs=q({},["caption","colgroup","col","thead","tbody","tfoot","tr","td","th","style","script","template"]),qs=function(n){var u;if(bt==="application/xhtml+xml")return;let p=(u=n.querySelectorAll)===null||u===void 0?void 0:u.call(n,Ts);!p||p.length===0||ae(p,d=>{ae(nn(E(d)),v=>{let k=Z(v);if(!(k===M.text?V(sl,v.data):k===M.element&&!Cs[Ie(J(v))]))return;let w=d;for(;w&&Ie(J(w))!=="table";)w=w===n?null:C(w);let O=w&&w!==n?C(w):null;if(O)try{O.insertBefore(v,w)}catch{}})})},ei=function(n){qs(n),n.normalize();let u=fr(n,!0),p=null,d=u.nextNode();for(;d;){let v=d.data;if(V(gn,v)&&(v=Kt(v,gn,""),d.data=v),V(fn,v)&&(v=gr(v),d.data=v),v&&Z(d)===M.text){if(p){let k=p.data,w=k[k.length-1]+v[0];V(fn,w)&&(p.data=gr(k+v[0]))}p=d}d=u.nextNode()}},mr=function(n){let u=ue?ue(n):null;return typeof u!="string"||W(u)!=="form"?!1:typeof n.nodeName!="string"||typeof n.textContent!="string"||typeof n.removeChild!="function"||n.attributes!==L(n)||typeof n.removeAttribute!="function"||typeof n.removeAttributeNode!="function"||typeof n.getAttributeNode!="function"||typeof n.setAttribute!="function"||typeof n.namespaceURI!="string"||typeof n.insertBefore!="function"||typeof n.hasChildNodes!="function"||n.nodeType!==ne(n)||n.childNodes!==E(n)},bo=function(n){if(!ne||typeof n!="object"||n===null)return null;try{let u=ne(n);return typeof u=="number"?u:null}catch{return null}},_t=function(n){return bo(n)===M.documentFragment},Lt=function(n){return bo(n)!==null};function _e(g,n,u){g.length!==0&&ae(g,p=>{p.call(e,n,u,qt)})}let $s=function(n,u){let p=!!vl[u],d=!!xl[u];return!p&&!d&&!_l[u]||Ce(n)!==ge?!1:p?n.hasChildNodes():Lt(n.firstElementChild)?!0:d&&typeof n.textContent=="string"&&V(qi,n.textContent)},Ls=function(n,u,p,d){return!!(Ke&&p===M.element&&!(u==="body"&&C(n)===d)&&n.hasChildNodes()&&!Lt(n.firstElementChild)&&V(qi,n.textContent)&&V(qi,n.innerHTML)||Ke&&p===M.element&&$s(n,u)||p===M.processingInstruction||Ke&&p===M.comment&&V(fl,n.data))},br=function(n,u){if(n instanceof RegExp)return V(n,u);if(n instanceof Function){for(var p=arguments.length,d=new Array(p>2?p-2:0),v=2;v<p;v++)d[v-2]=arguments[v];return!!n(u,...d)}return!1},Rs=function(n,u,p){if(!Ct[u]&&vo(u)&&br(xe.tagNameCheck,u))return!1;if(jr&&!Je[u]&&!Je[Ie(u)]){let d=C(n),v=E(n);if(v&&d&&n!==p){let k=v.length;for(let w=k-1;w>=0;--w)d.insertBefore(v[w],j(n))}}return Ue(n),!0},xo=function(n,u,p,d){return n.length===0?u:u===p||u===d?Qt(u):u},Rt=function(n,u){return n===u||C(n)!==null?!1:(Wr&&$t(n),fo(n),!0)},zs=function(n,u){if(Ss(n),_e(G.beforeSanitizeElements,n,null),Rt(n,u))return!0;if(mr(n))return Ue(n),!0;let p=W(J(n)),d=Z(n);if(B=xo(G.uponSanitizeElement,B,Mr,ar),_e(G.uponSanitizeElement,n,{tagName:p,allowedTags:B}),Rt(n,u))return!0;if(Ls(n,p,d,u))return Ue(n),!0;if((Ct[p]||!(Fe.tagCheck instanceof Function&&Fe.tagCheck(p))&&!B[p])&&Rs(n,p,u))return!0;if(d===M.element&&!xs(n)||(p==="noscript"||p==="noembed"||p==="noframes")&&V(gl,n.innerHTML))return Ue(n),!0;if($e&&d===M.text){let v=n.textContent,k=gr(v);v!==k&&(Zt(e.removed,{element:n.cloneNode()}),n.textContent=k)}return _e(G.afterSanitizeElements,n,null),Rt(n,u)},_o=function(n,u,p){if(Yi[u]||go(u,n)||Qi&&(u==="id"||u==="name")&&(p in t||p in fs))return!1;let d=F[u]||Fe.attributeCheck instanceof Function&&Fe.attributeCheck(u,n);if(Br&&V(rs,u)||Ki&&V(is,u))return!0;if(!d)return vo(n)&&br(xe.tagNameCheck,n)&&br(xe.attributeNameCheck,u,n)||u==="is"&&xe.allowCustomizedBuiltInElements&&br(xe.tagNameCheck,p);if(oo[u])return!0;let v=Kt(p,ns,"");return V(Zi,v)||(u==="src"||u==="xlink:href"||u==="href")&&n!=="script"&&Ai(p,"data:")===0&&ro[n]||Xi&&!V(os,v)?!0:!p},Ps=q({},["annotation-xml","color-profile","font-face","font-face-format","font-face-name","font-face-src","font-face-uri","missing-glyph"]),vo=function(n){return!Ps[Ie(n)]&&V(ss,n)},Is=function(n,u,p,d){if(te&&typeof b=="object"&&typeof b.getAttributeType=="function"&&!p)switch(b.getAttributeType(n,u)){case"TrustedHTML":return Ne(d);case"TrustedScriptURL":return Or(d)}return d},Os=function(n,u,p,d){try{return p?n.setAttributeNS(p,u,d):n.setAttribute(u,d),mr(n)?(Ue(n),!1):!0}catch{return xt(u,n),!1}},yo=function(n,u){return Ke&&V(ml,u)?!0:Ie(n)==="attributename"&&Ai(u,"href")!==-1},Ds=function(n,u){if(_e(G.beforeSanitizeAttributes,n,null),Rt(n,u))return;let p=dt(n);if(!p||mr(n))return;F=xo(G.uponSanitizeAttribute,F,Nr,lr);let d={attrName:"",attrValue:"",keepAttr:!0,allowedAttributes:F,forceKeepAttr:void 0},v=p.length,k=W(J(n));for(;v--;){let w=p[v];if(!w)continue;let O=w.name,Re=w.namespaceURI,ve=w.value,ye=W(O),et=ve,X=O==="value"?et:Va(et),ie=!1;if(d.attrName=ye,d.attrValue=X,d.keepAttr=!0,d.forceKeepAttr=void 0,_e(G.uponSanitizeAttribute,n,d),X=d.attrValue,Ji&&(ye==="id"||ye==="name")&&Ai(X,eo)!==0&&(xt(O,n,w),X=eo+X,ie=!0),yo(O,X)){xt(O,n,w);continue}if(!d.forceKeepAttr){if(!d.keepAttr){xt(O,n,w);continue}if(!Fr&&V(bn,X)){xt(O,n,w);continue}if($e&&(X=gr(X)),!_o(k,ye,X)){xt(O,n,w);continue}X=Is(k,ye,Re,X),X!==et&&Os(n,O,Re,X)&&ie&&on(e.removed)}}_e(G.afterSanitizeAttributes,n,null),Rt(n,u)},ti=function(n,u){zs(n,u),Ds(n,u),_t(n.content)&&ri(n.content)},ri=function(n){let u=null,p=fr(n);for(_e(G.beforeSanitizeShadowDOM,n,null);u=p.nextNode();)if(_e(G.uponSanitizeShadowNode,u,null),ti(u,n),Z(u)===M.element){let d=Q(u);_t(d)&&(ii(d),ri(d))}$e&&ei(n),_e(G.afterSanitizeShadowDOM,n,null)},ii=function(n){let u=[{node:n,shadow:null}];for(;u.length>0;){let p=u.pop();if(p.shadow){ri(p.shadow);continue}let d=p.node,v=Z(d)===M.element,k=E(d);if(k)for(let w=k.length-1;w>=0;--w)u.push({node:k[w],shadow:null});if(v){let w=ue?ue(d):null;if(typeof w=="string"&&W(w)==="template"){let O=d.content;_t(O)&&u.push({node:O,shadow:null})}}if(v){let w=Q(d);_t(w)&&u.push({node:null,shadow:w},{node:w,shadow:null})}}},Ms=function(n){let u=arguments.length>1&&arguments[1]!==void 0?arguments[1]:{},p=null,d=null,v=null,k=null;if(Gr=!n,Gr&&(n="<!-->"),typeof n!="string"&&!Lt(n)&&(n=Qa(n),typeof n!="string"))throw Ee("dirty is not a string, aborting");if(!e.isSupported)return n;sr?(B=ar,F=lr):dr(u),hr=qt,e.removed=[];let w=Wr&&typeof n!="string"&&Lt(n),O=[],Re=Le,ve=Qe;if(w){Es(n),O=Xr(n);let ie=J(n);if(typeof ie=="string"){let zt=W(ie);if(!B[zt]||Ct[zt])throw Qr(n,O),Ee("root node is forbidden and cannot be sanitized in-place")}if(mr(n))throw Qr(n,O),Ee("root node is clobbered and cannot be sanitized in-place");Le=yi(),Qe=Wa()}else if(Lt(n)){p=mo("<!---->");let ie=p.ownerDocument;d=ie.importNode(n,!0);let zt=d.nodeType===M.element&&Ce(d)===ge;zt&&ie.body&&d.nodeName==="BODY"?(ie.documentElement.replaceChild(d,ie.body),p=d):zt&&d.nodeName==="HTML"?(ie.replaceChild(d,ie.documentElement),p=d):p.appendChild(d),ii(p)}else{if(!ft&&!$e&&!Xe&&n.indexOf("<")===-1)return Be(n);if(p=mo(n),!p)return ft?null:Hr?K:""}p&&Ur&&Ue(p.firstChild);let ye=w?n:p,et=null;try{w&&(et=vs(O),ii(n));let ie=fr(ye);for(;v=ie.nextNode();)ti(v,ye);w&&ws(n,O)}catch(ie){throw w&&Qr(n,O),ie}finally{et&&ys(et),Le=Re,Qe=ve}if(w){if(po(n,O))throw Ee("a node selected for removal could not be safely returned; refusing to sanitize in place");return $e&&Jr(n),n}if(ft){if($e&&Jr(p),cr)for(k=Kn.call(p.ownerDocument);p.firstChild;)k.appendChild(p.firstChild);else k=p;return(F.shadowroot||F.shadowrootmode)&&(k=Qn.call(o,k,!0)),k}$e&&ei(p);let X=Xe?p.outerHTML:p.innerHTML;return Xe&&B["!doctype"]&&p.ownerDocument&&p.ownerDocument.doctype&&p.ownerDocument.doctype.name&&V(pl,p.ownerDocument.doctype.name)&&(X="<!DOCTYPE "+p.ownerDocument.doctype.name+`>
`+X),Be(X)};return e.sanitize=function(g){let n=arguments.length>1&&arguments[1]!==void 0?arguments[1]:{},u=hr,p=B,d=F,v=e.removed;hr=null;try{return Ms(g,n)}finally{hr=u,u&&(sr||dr(u),B=p,F=d,e.removed=v)}},e.setConfig=function(){let g=arguments.length>0&&arguments[0]!==void 0?arguments[0]:{};dr(g),sr=!0,ar=B,lr=F},e.clearConfig=function(){qt=null,sr=!1,ar=null,lr=null,te=re,K=""},e.isValidAttribute=function(g,n,u){qt||dr({});let p=W(g),d=W(n);return typeof u=="string"&&(yo(n,u)||!Fr&&V(bn,u))?!1:_o(p,d,u)},e.addHook=function(g,n){typeof n=="function"&&oe(G,g)&&Zt(G[g],n)},e.removeHook=function(g,n){if(oe(G,g)){if(n!==void 0){let u=Ua(G[g],n);return u===-1?void 0:Ha(G[g],u,1)[0]}return on(G[g])}},e.removeHooks=function(g){oe(G,g)&&(G[g]=[])},e.removeAllHooks=function(){G=xn()},e}var An=wn();function Mi(){return{async:!1,breaks:!1,extensions:null,gfm:!0,hooks:null,pedantic:!1,renderer:null,silent:!1,tokenizer:null,walkTokens:null}}var ht=Mi();function In(r){ht=r}var ct={exec:()=>null};function lt(r){let e=[];return t=>{let o=Math.max(0,Math.min(3,t-1)),i=e[o];return i||(i=r(o),e[o]=i),i}}function A(r,e=""){let t=typeof r=="string"?r:r.source,o={replace:(i,s)=>{let a=typeof s=="string"?s:s.source;return a=a.replace(I.caret,"$1"),t=t.replace(i,a),o},getRegex:()=>new RegExp(t,e)};return o}var On=((r="")=>{try{return!!new RegExp("(?<=1)(?<!1)"+r)}catch{return!1}})(),Dn="^ *([^\\n ].*)\\n {0,3}((?:\\| *)?:?-+:? *(?:\\| *:?-+:? *)*(?:\\| *)?)",I={codeRemoveIndent:/^(?: {0,3}\t| {1,4})/gm,listInterruptsParagraph:/^ {0,3}(?:[*+-]|0{0,8}1[.)])[ \t]+[^ \t\n]/,outputLinkReplace:/\\([\[\]])/g,indentCodeCompensation:/^( {1,3})(?:`{3}|~{3})/,beginningSpace:/^[ \t]{1,3}/,endingHash:/#$/,startingSpaceChar:/^ /,endingSpaceChar:/ $/,endingSpaceTabChar:/[ \t]$/,nonSpaceChar:/[^ ]/,newLineCharGlobal:/\n/g,tabCharGlobal:/\t/g,leadingSpaceTab:/^[ \t]+/,multipleSpaceGlobal:/\s+/g,multipleSpaceTabGlobal:/[ \t\r\n]+/g,blankLine:/^[ \t]*$/,doubleBlankLine:/\n[ \t]*\n[ \t]*$/,textIndentedContinuation:/^(?:\n(?: {4}| {0,3}\t)[ \t]*[^ \t\n][^\n]*)+/,blockquoteStart:/^ {0,3}>/,blockquoteSetextReplace:/\n {0,3}((?:=+|-+)[ \t]*)(?=\n|$)/g,blockquoteSetextReplace2:/^ {0,3}>[ \t]?/gm,blockquoteMarkerWhitespace:/^( {0,3}>)(\t[ \t]*)/gm,blockquoteFenceOpen:/^ {0,3}(`{3,}(?=[^`]*$)|~{3,})/,blockquoteFenceClose:/^ {0,3}(`{3,}|~{3,})[ \t]*$/,blockquoteListItemStart:/^ {0,3}(?:[*+-]|\d{1,9}[.)])(?:[ \t]|$)/,nestedBlockMarker:/^ {0,3}(?:(?:[*+-]|\d{1,9}[.)])(?: |$)|> ?)/,listReplaceNesting:/^ {1,4}(?=( {4})*[^ ])/g,listIsTask:/^\[[ xX]\][ \t]+\S/,listReplaceTask:/^\[[ xX]\][ \t]+/,listTaskCheckbox:/\[[ xX]\]/,anyLine:/\n.*\n/,hrefBrackets:/^<(.*)>$/,tableHeader:new RegExp(Dn+"(?:\\n|$)"),tableDelimiter:/[:|]/,tableAlignChars:/^\||\| *$/g,tableRowBlankLine:/\n[ \t]*$/,tableAlignRight:/^ *-+: *$/,tableAlignCenter:/^ *:-+: *$/,tableAlignLeft:/^ *:-+ *$/,startATag:/^<a /i,endATag:/^<\/a>/i,startPreScriptTag:/^<(pre|code|kbd|script)(\s|>)/i,endPreScriptTag:/^<\/(pre|code|kbd|script)(\s|>)/i,startAngleBracket:/^</,endAngleBracket:/>$/,pedanticHrefTitle:/^([^'"]*[^\s])\s+(['"])(.*)\2/,unicodeAlphaNumeric:/[\p{L}\p{N}]/u,numericCharacterReference:/&#(?:(\d{1,7})|[Xx]([A-Fa-f0-9]{1,6}));/,numericCharacterReferenceOrAmpersand:/&#(?:(\d{1,7})|[Xx]([A-Fa-f0-9]{1,6}));|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/g,escapeTest:/[&<>"']/,escapeReplace:/[&<>"']/g,escapeTestNoEncode:/[<>"']|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/,escapeReplaceNoEncode:/[<>"']|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/g,caret:/(^|[^\[])\^/g,percentDecode:/%25/g,findPipe:/\|/g,splitPipe:/ \|/,slashPipe:/\\\|/g,carriageReturn:/\r\n|\r/g,spaceLine:/^ +$/gm,notSpaceStart:/^\S*/,endingNewline:/\n$/,listItemRegex:r=>new RegExp(`^( {0,3}${r})((?:[	 ][^\\n]*)?(?:\\n|$))`),nextBulletRegex:lt(r=>new RegExp(`^ {0,${r}}(?:[*+-]|\\d{1,9}[.)])((?:[ 	][^\\n]*)?(?:\\n|$))`)),hrRegex:lt(r=>new RegExp(`^ {0,${r}}((?:-[ 	]*){3,}|(?:_[ 	]*){3,}|(?:\\*[ 	]*){3,})(?:\\n+|$)`)),fencesBeginRegex:lt(r=>new RegExp(`^ {0,${r}}(?:\`{3,}(?=[^\`\\n]*(?:\\n|$))|~~~)`)),headingBeginRegex:lt(r=>new RegExp(`^ {0,${r}}#{1,6}(?:\\s|$)`)),pedanticHeadingBeginRegex:lt(r=>new RegExp(`^ {0,${r}}#`)),htmlBeginRegex:lt(r=>new RegExp(`^ {0,${r}}(?:</?(?:${Bi})(?:[ \\t]+|$|/?>)|<(?:(?:script|pre|style|textarea)(?:[\\s>]|$)|!--)|<\\?|<![A-Za-z]|<!\\[CDATA\\[)`,"i")),blockquoteBeginRegex:lt(r=>new RegExp(`^ {0,${r}}>`)),nestedContainerMarkers:/^(?: {0,3}(?:(?:[*+-]|\d{1,9}[.)])[ \t]+|>[ \t]?))+/},wl=/^(?:[ \t]*(?:\n|$))+/,Al=/^((?: {4}| {0,3}\t)[^\n]+(?:\n(?:[ \t]*(?:\n|$))*)?)+/,Sl=/^ {0,3}(`{3,}(?=[^`\n]*(?:\n|$))|~{3,})([^\n]*)(?:\n|$)(?:|([\s\S]*?)(?:\n|$))(?: {0,3}(?:(?=`)\1`*|(?=~)\1~*)[ \t]*(?=\n|$)|$)/,rr=/^ {0,3}((?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/,El=/^ {0,3}(#{1,6})(?=\s|$)(.*)(?:\n+|$)/,Ni=/ {0,3}(?:[*+-]|\d{1,9}[.)])/,Bi="address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|meta|nav|noframes|ol|optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul",ir=A(" {0,3}(?:</?(?:tag)(?:[ \\t]+|\\n|/?>)|<(?:(?:script|pre|style|textarea)(?:[\\s>]|$)|!--)|<\\?|<![A-Za-z]|<!\\[CDATA\\[)").replace("tag",Bi).getRegex(),Mn=/^(?!bull |blockCode|fences|blockquote|heading|html|table)((?:.|\n(?![ \t]*\n|bull |fences|blockquote|heading|hr|html|table))+?)\n {0,3}(=+|-+)[ \t]*(?:\n+|$)/,Nn=A(Mn).replace(/bull/g,Ni).replace(/blockCode/g,/(?: {4}| {0,3}\t)/).replace(/fences/g,/ {0,3}(?:`{3,}(?=[^`\n]*(?:\n|$))|~{3,})/).replace(/blockquote/g,/ {0,3}>/).replace(/heading/g,/ {0,3}#{1,6}(?:\s|$)/).replace(/hr/g,/ {0,3}(?:(?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/).replace(/\|table/g,"").replace(/html/g,ir).getRegex(),Tl=A(Mn).replace(/bull/g,Ni).replace(/blockCode/g,/(?: {4}| {0,3}\t)/).replace(/fences/g,/ {0,3}(?:`{3,}(?=[^`\n]*(?:\n|$))|~{3,})/).replace(/blockquote/g,/ {0,3}>/).replace(/heading/g,/ {0,3}#{1,6}(?:\s|$)/).replace(/hr/g,/ {0,3}(?:(?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/).replace(/table/g,/ {0,3}\|?(?:[:\- ]*\|)+[\:\- ]*\n/).replace(/html/g,ir).getRegex(),Fi=/^([^\n]+(?:\n(?!hr|heading|lheading|blockquote|fences|list|html|table|[ \t]+\n)[^\n]+)*)/,Cl=/^[^\n]+/,Ui=/(?!\s*\])(?:\\[\s\S]|[^\[\]\\\n]|\n(?![ \t]*\n))+/,ql=A(/^ {0,3}\[(label)\]: *(?:\n[ \t]*)?([^<\s][^\s]*|<(?:\\.|[^\n<>\\])*>)(?:(?: +(?:\n[ \t]*)?| *\n[ \t]*)(title))? *(?:\n+|$)/).replace("label",Ui).replace("title",/(?:"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\\n]|\n(?!\n))*'|\((?:\\[\s\S]|[^()\\])*\))/).getRegex(),$l=A(/^(bull)([ \t][^\n]*?)?(?:\n|$)/).replace(/bull/g,Ni).getRegex(),Hi=/<!--(?:-?>|[\s\S]*?(?:-->|$))/,Ll=A("^ {0,3}(?:<(script|pre|style|textarea)[\\s>][\\s\\S]*?(?:</\\1>[^\\n]*\\n*|$)|comment[^\\n]*(\\n+|$)|<\\?[\\s\\S]*?(?:\\?>[^\\n]*\\n*|$)|<![A-Z][\\s\\S]*?(?:>[^\\n]*\\n*|$)|<!\\[CDATA\\[[\\s\\S]*?(?:\\]\\]>[^\\n]*\\n*|$)|</?(tag)(?:[ \\t]+|\\n|/?>|$)[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$)|<(?!(?:script|pre|style|textarea)(?![a-z0-9-]))([a-z][a-z0-9-]*)(?:attribute)*?[ \\t]*/?>(?=[ \\t]*(?:\\n|$))[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$)|</[a-z][a-z0-9-]*\\s*>(?=[ \\t]*(?:\\n|$))[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$))","i").replace("comment",Hi).replace("tag",Bi).replace("attribute",/[ \t]+[a-zA-Z:_][\w.:-]*(?:[ \t]*=[ \t]*"[^"\n]*"|[ \t]*=[ \t]*'[^'\n]*'|[ \t]*=[ \t]*[^\s"'=<>`]+)?/).getRegex(),Bn=r=>A(Fi).replace("hr",rr).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("|lheading","").replace("|table","").replace("blockquote"," {0,3}>").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*(?:\\n|$))|~~~)[^\\n]*(?:\\n|$)").replace("list",r).replace("html",ir).getRegex(),Rl=Bn(I.listInterruptsParagraph),zl=Bn(/ {0,3}(?:[*+-]|\d{1,9}[.)])(?:[ \t]|\n|$)/),Sn=/ {0,3}> ?(?:(?!blank)(paragraph)|[^\n]*)(?:\n|$)/,Pl=A(/^(first)(?:next)*/).replace("first",A(Sn).replace("blank",/[ \t]*(?:\n|$)| {4}/).getRegex()).replace("next",A(Sn).replace("blank",/[ \t]*(?:\n|$)/).getRegex()).replace(/paragraph/g,zl).getRegex(),ji={blockquote:Pl,code:Al,def:ql,fences:Sl,heading:El,hr:rr,html:Ll,lheading:Nn,list:$l,newline:wl,paragraph:Rl,table:ct,text:Cl},Il=A(Dn+"(?:\\n((?:(?! *\\n|hr|heading|blockquote|code|fences|list|html).*(?:\\n|$))*)\\n*|$)").replace("hr",rr).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("blockquote"," {0,3}>").replace("code","(?: {4}| {0,3}	)[^\\n]").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*(?:\\n|$))|~~~)[^\\n]*(?:\\n|$)").replace("list"," {0,3}(?:[*+-]|0{0,8}1[.)])[ \\t]").replace("html",ir).getRegex(),Ol={...ji,lheading:Tl,table:Il,paragraph:A(Fi).replace("hr",rr).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("|lheading","").replace("table",I.tableHeader).replace("blockquote"," {0,3}>").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*(?:\\n|$))|~~~)[^\\n]*(?:\\n|$)").replace("list",I.listInterruptsParagraph).replace("html",ir).getRegex()},Dl={...ji,html:A(`^ *(?:comment(?: *\\n|\\s*$)|<(tag)[\\s\\S]+?</\\1>(?: *\\n{2,}|\\s*$)|<tag(?:"[^"]*"|'[^']*'|\\s[^'"/>\\s]*)*?/?>(?: *\\n{2,}|\\s*$))`).replace("comment",Hi).replace(/tag/g,"(?!(?:a|em|strong|small|s|cite|q|dfn|abbr|data|time|code|var|samp|kbd|sub|sup|i|b|u|mark|ruby|rt|rp|bdi|bdo|span|br|wbr|ins|del|img)\\b)\\w+(?!:|[^\\w\\s@]*@)\\b").getRegex(),def:/^ *\[([^\]]+)\]: *<?([^\s>]+)>?(?: +(["(][^\n]+[")]))? *(?:\n+|$)/,heading:/^(#{1,6})(.*)(?:\n+|$)/,fences:ct,lheading:/^(.+?)\n {0,3}(=+|-+) *(?:\n+|$)/,paragraph:A(Fi).replace("hr",rr).replace("heading",` *#{1,6} *[^
]`).replace("|table","").replace("blockquote"," {0,3}>").replace("|fences","").replace("|list","").replace("|html","").replace("|tag","").replace("lheading",Nn).getRegex()},Ml=/^\\([!"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])/,Nl=/^(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/,Fn=/^( {2,}|\\)\n(?!\s*$)[ \t]*/,Bl=/^(`+|[^`])(?:(?= {2,}\n)|[\s\S]*?(?:(?=[\\<!\[`*_]|\b_|$)|[^ ](?= {2,}\n)))/,Te=/[\p{P}\p{S}]/u,Et=/[\s\p{P}\p{S}]/u,or=/[^\s\p{P}\p{S}]/u,Fl=A(/^((?![*_])punctSpace)/,"u").replace(/punctSpace/g,Et).getRegex(),Ul=/[\p{Pi}\p{Ps}"']/u,Un=/(?!~)[\p{P}\p{S}]/u,Hl=/(?!~)[\s\p{P}\p{S}]/u,jl=/(?:[^\s\p{P}\p{S}]|~)/u,Wl=A(/link|precode-code|html/,"g").replace("link",/\[(?:[^\[\]`]|(?<a>`+)[^`]+\k<a>(?!`))*?\]\((?:\\[\s\S]|[^\\\(\)]|\((?:\\[\s\S]|[^\\\(\)])*\))*\)/).replace("precode-",On?"(?<!`)()":"(^^|[^`])").replace("code",/(?<b>`+)[^`]+\k<b>(?!`)/).replace("html",/<(?! )[^<>]*?>/).getRegex(),Hn=/^(?:\*+(?:((?!\*)punct)|([^\s*]))?)|^_+(?:((?!_)punct)|([^\s_]))?/,Gl=A(Hn,"u").replace(/punct/g,Te).getRegex(),Vl=A(Hn,"u").replace(/punct/g,Un).getRegex(),Zl=/^(?:\*+(?:((?!\*)(?!openQuote)punct)|([^\s*]))?)|^_+(?:((?!_)(?!openQuote)punct)|([^\s_]))?/,Yl=A(Zl,"u").replace(/openQuote/g,Ul).replace(/punct/g,Te).getRegex(),jn="^[^_*]*?__[^_*]*?\\*[^_*]*?(?=__)|[^*]+(?=[^*])|(?!\\*)punct(\\*+)(?=[\\s]|$)|notPunctSpace(\\*+)(?!\\*)(?=punctSpace|$)|(?!\\*)punctSpace(\\*+)(?=notPunctSpace)|[\\s](\\*+)(?!\\*)(?=punct)|(?!\\*)punct(\\*+)(?!\\*)(?=punct)|notPunctSpace(\\*+)(?=notPunctSpace)",Kl=A(jn,"gu").replace(/notPunctSpace/g,or).replace(/punctSpace/g,Et).replace(/punct/g,Te).getRegex(),Xl=A(jn,"gu").replace(/notPunctSpace/g,jl).replace(/punctSpace/g,Hl).replace(/punct/g,Un).getRegex(),Ql="^[^_*]*?__[^_*]*?\\*[^_*]*?(?=__)|[^*]+(?=[^*])|(?!\\*)punct(\\*+)(?=[\\s]|$)|notPunctSpace(\\*+)(?!\\*)(?=punctSpace|$)|(?!\\*)[\\s](\\*+)(?=notPunctSpace)|[\\s](\\*+)(?!\\*)(?=punct)|(?!\\*)punct(\\*+)(?!\\*)(?=punct)|(?:(?!\\*)punct|notPunctSpace)(\\*+)(?!\\*)(?=notPunctSpace)",Jl=A(Ql,"gu").replace(/notPunctSpace/g,or).replace(/punctSpace/g,Et).replace(/punct/g,Te).getRegex(),ec=A("^[^_*]*?\\*\\*[^_*]*?_[^_*]*?(?=\\*\\*)|[^_]+(?=[^_])|(?!_)punct(_+)(?=[\\s]|$)|notPunctSpace(_+)(?!_)(?=punctSpace|$)|(?!_)punctSpace(_+)(?=notPunctSpace)|[\\s](_+)(?!_)(?=punct)|(?!_)punct(_+)(?!_)(?=punct)","gu").replace(/notPunctSpace/g,or).replace(/punctSpace/g,Et).replace(/punct/g,Te).getRegex(),tc="^[^_*]*?\\*\\*[^_*]*?_[^_*]*?(?=\\*\\*)|[^_]+(?=[^_])|(?!_)punct(_+)(?=[\\s]|$)|notPunctSpace(_+)(?!_)(?=punctSpace|$)|(?!_)[\\s](_+)(?=notPunctSpace)|[\\s](_+)(?!_)(?=punct)|(?!_)punct(_+)(?!_)(?=punct)|(?:(?!_)punct|notPunctSpace)(_+)(?!_)(?=notPunctSpace)",rc=A(tc,"gu").replace(/notPunctSpace/g,or).replace(/punctSpace/g,Et).replace(/punct/g,Te).getRegex(),ic=A(/^~~?(?:((?!~)punct)|[^\s~])/,"u").replace(/punct/g,Te).getRegex(),oc="^[^~]+(?=[^~])|(?!~)punct(~~?)(?=[\\s]|$)|notPunctSpace(~~?)(?!~)(?=punctSpace|$)|(?!~)punctSpace(~~?)(?=notPunctSpace)|[\\s](~~?)(?!~)(?=punct)|(?!~)punct(~~?)(?!~)(?=punct)|notPunctSpace(~~?)(?=notPunctSpace)",nc=A(oc,"gu").replace(/notPunctSpace/g,or).replace(/punctSpace/g,Et).replace(/punct/g,Te).getRegex(),sc=A(/\\(punct)/,"gu").replace(/punct/g,Te).getRegex(),ac=A(/(`+)(?:[^`]|[^`][\s\S]*?[^`])\1(?!`)|`+|\\(punct)/,"gu").replace(/punct/g,Te).getRegex(),lc=A(/^<(scheme:[^\s\x00-\x1f<>]*|email)>/).replace("scheme",/[a-zA-Z][a-zA-Z0-9+.-]{1,31}/).replace("email",/[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+(@)[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+(?![-_])/).getRegex(),cc=A(Hi).replace("(?:-->|$)","-->").getRegex(),uc=A("^comment|^</[a-zA-Z][a-zA-Z0-9-]*\\s*>|^<[a-zA-Z][a-zA-Z0-9-]*(?:attribute)*?\\s*/?>|^<\\?[\\s\\S]*?\\?>|^<![a-zA-Z]+\\s[\\s\\S]*?>|^<!\\[CDATA\\[[\\s\\S]*?\\]\\]>").replace("comment",cc).replace("attribute",/\s+[a-zA-Z:_][\w.:-]*(?:\s*=\s*"[^"]*"|\s*=\s*'[^']*'|\s*=\s*[^\s"'=<>`]+)?/).getRegex(),Wn=/\[(?:\\[\s\S]|[^\[\]\\])*\]/,Rr=A(/(?:\[(?:brackets|\\[\s\S]|[^\[\]\\])*\]|\\[\s\S]|`+(?!`)[^`]*?`+(?!`)|``+(?=\])|[^\[\]\\`])*?/).replace("brackets",Wn).getRegex(),Ir=/\\[^ \t\n\x00-\x1f]|\\(?=[ \t\n])|[^ \t\n\x00-\x1f\\()]/,pc=A(/\((?:char)*\)/).replace("char",Ir).getRegex(),hc=A(/\((?:char|p1)*\)/).replace("char",Ir).replace("p1",pc).getRegex(),dc=A(/\((?:char|p2)*\)/).replace("char",Ir).replace("p2",hc).getRegex(),fc=A(/(?!<)(?:char|p3)+/).replace("char",Ir).replace("p3",dc).getRegex(),gc=A(/^!?\[(label)\]\([ \t\n]*(href)(?:(?:[ \t]+(?:\n[ \t]*)?|\n[ \t]*)(title))?[ \t\n]*\)/).replace("label",Rr).replace("href",A(/<(?:\\.|[^\n<>\\])*>|bareHref|(?=\))/).replace("bareHref",fc).getRegex()).replace("title",/"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|\((?:\\[\s\S]|[^)\\])*\)/).getRegex(),mc=A(/^!?\[(label)\]\[(ref)\]/).replace("label",Rr).replace("ref",Ui).getRegex(),bc=A(/^!?\[(ref)\](?:\[\])?/).replace("ref",Ui).getRegex(),En=/(?!\s*\])(?:\\[\s\S]|[^\[\]\\]){1,999}/,xc=A(/(?:[^\[\]\\`]*(?:\[(?:brackets|\\[\s\S]|[^\[\]\\])*\]|\\[\s\S]|`+(?!`)[^`]*?`+(?!`)|``+(?=\]))){0,999}?[^\[\]\\`]*?/).replace("brackets",Wn).getRegex(),_c=A("reflink|nolink(?!\\()","g").replace("reflink",A(/^!?\[(label)\]\[(ref)\]/).replace("label",xc).replace("ref",En).getRegex()).replace("nolink",A(/^!?\[(ref)\](?:\[\])?/).replace("ref",En).getRegex()).getRegex(),Tn=/[hH][tT][tT][pP][sS]?|[fF][tT][pP]/,vc=/[A-Za-z0-9._+-]+@[a-zA-Z0-9-_]+(?:\.[a-zA-Z0-9-_]*[a-zA-Z0-9])+(?![\w-])/,yc=A(/(?:mailto:email|xmpp:email(?:\/[A-Za-z0-9@.]+)?)/).replace(/email/g,vc).getRegex(),Wi={_backpedal:ct,anyPunctuation:sc,anyPunctuationOutsideCode:ac,autolink:lc,blockSkip:Wl,br:Fn,code:Nl,del:ct,delLDelim:ct,delRDelim:ct,emStrongLDelim:Gl,emStrongRDelimAst:Kl,emStrongRDelimUnd:ec,escape:Ml,link:gc,nolink:bc,punctuation:Fl,reflink:mc,reflinkSearch:_c,tag:uc,text:Bl,url:ct},kc={...Wi,emStrongLDelim:Yl,emStrongRDelimAst:Jl,emStrongRDelimUnd:rc,link:A(/^!?\[(label)\]\((.*?)\)/).replace("label",Rr).getRegex(),reflink:A(/^!?\[(label)\]\s*\[([^\]]*)\]/).replace("label",Rr).getRegex()},Pi={...Wi,emStrongRDelimAst:Xl,emStrongLDelim:Vl,delLDelim:ic,delRDelim:nc,url:A(/^emailProtocol|^((?:protocol):\/\/|www\.)(?:[a-zA-Z0-9\-]+\.?)+[^\s<]*|^email/).replace("emailProtocol",yc).replace("protocol",Tn).replace("email",/[A-Za-z0-9._+-]+(@)[a-zA-Z0-9-_]+(?:\.[a-zA-Z0-9-_]*[a-zA-Z0-9])+(?![\w-])/).getRegex(),_backpedal:/(?:[^?!.,:;*_'"~()&]+|\([^)]*\)|&(?![a-zA-Z0-9]+;$)|[?!.,:;*_'"~)]+(?!$))+/,del:/^(~~?)(?=[^\s~])((?:\\[\s\S]|[^\\])*?(?:\\[\s\S]|[^\s~\\]))\1(?=[^~]|$)/,text:A(/^(?:[A-Za-z0-9.+-]+(?=@)|[^a-zA-Z0-9](?=emailProtocol)|(`+|~+|[^`~])(?:(?=[`~])|(?= {2,}\n)|(?=[a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-]+@)|[\s\S]*?(?:(?=[\\<!\[`*~_]|\b_|protocol:\/\/|wwwStart|$)|[^ ](?= {2,}\n)|[^a-zA-Z0-9](?=emailProtocol)|[^a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-](?=[a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-]+@))))/).replace("protocol",Tn).replace(/emailProtocol/g,/(?:mailto|xmpp):/).replace("wwwStart",On?"(?<![^\\s*_~(])www\\.":"www\\.").getRegex()},wc={...Pi,br:A(Fn).replace("{2,}","*").getRegex(),text:A(Pi.text).replace("\\b_","\\b_| {2,}\\n").replace(/\{2,\}/g,"*").getRegex()},Lr={normal:ji,gfm:Ol,pedantic:Dl},Jt={normal:Wi,gfm:Pi,breaks:wc,pedantic:kc},Ac={"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"},Cn=r=>Ac[r];function le(r,e){if(e){if(I.escapeTest.test(r))return r.replace(I.escapeReplace,Cn)}else if(I.escapeTestNoEncode.test(r))return r.replace(I.escapeReplaceNoEncode,Cn);return r}function Sc(r){return I.numericCharacterReference.test(r)?r.replace(I.numericCharacterReferenceOrAmpersand,(e,t,o)=>{if(t===void 0&&o===void 0)return"&amp;";let i=t===void 0?Number.parseInt(o,16):Number.parseInt(t,10);return i===0||i>1114111||i>=55296&&i<=57343?"\uFFFD":i===38?"&amp;":String.fromCodePoint(i)}):r}function qn(r){try{r=encodeURI(r).replace(I.percentDecode,"%")}catch{return null}return r}function zi(r,e){let t=r.replace(I.findPipe,(s,a,c)=>{let l=!1,f=a;for(;--f>=0&&c[f]==="\\";)l=!l;return l?"|":" |"}),o=t.split(I.splitPipe),i=0;if(o[0].trim()||o.shift(),o.length>0&&!o.at(-1)?.trim()&&o.pop(),e)if(o.length>e)o.splice(e);else for(;o.length<e;)o.push("");for(;i<o.length;i++)o[i]=o[i].trim().replace(I.slashPipe,"|");return o}function Oe(r,e,t){let o=r.length;if(o===0)return"";let i=0;for(;i<o;){let s=r.charAt(o-i-1);if(s===e&&!t)i++;else if(s!==e&&t)i++;else break}return r.slice(0,o-i)}function $n(r){let e=r.split(`
`),t=e.length-1;for(;t>=0&&I.blankLine.test(e[t]);)t--;return e.length-t<=2?r:e.slice(0,t+1).join(`
`)}function zr(r,e=!1){let t=e?I.multipleSpaceGlobal:I.multipleSpaceTabGlobal;return r.trim().replace(t," ").toLowerCase().toUpperCase().toLowerCase()}function Ln(r,e){if(r.indexOf(e[0])===-1&&r.indexOf(e[1])===-1)return-1;let t=0;for(let o=0;o<r.length;o++)if(r[o]==="\\")o++;else if(r[o]===e[0])t++;else if(r[o]===e[1]&&(t--,t<0))return o;return t>0?-2:-1}var St=new WeakMap;function Gi(r){let e={"*":-1,_:-1},t=-1,o=r.length;for(let i=0;i<o;i++){let s=r[i];if(s!=="*"&&s!=="_"&&s!=="~")continue;let a=i===0?`
`:r[i-1],c=i+1;for(;c<o&&r[c]===s;)c++;a!==" "&&a!=="	"&&a!==`
`&&a!=="\r"&&a!=="\f"&&(s==="~"?t=i:e[s]=i),i=c-1}return{maskedSrc:r,lastPossibleEmStrongCloserIndex:e,lastPossibleDelCloserIndex:t}}function Ec(r,e){let t=Gi(e),o=St.get(r);o?o.push(t):St.set(r,[t])}function Tc(r){let e=St.get(r);e&&(e.pop(),e.length===0&&St.delete(r))}function Gn(r,e,t){let o=St.get(r)?.at(-1);return o&&o.maskedSrc===e?o.lastPossibleEmStrongCloserIndex[t]:Gi(e).lastPossibleEmStrongCloserIndex[t]}function Vn(r,e){let t=St.get(r)?.at(-1);return t&&t.maskedSrc===e?t.lastPossibleDelCloserIndex:Gi(e).lastPossibleDelCloserIndex}function er(r,e=0){let t=e,o="";for(let i of r)if(i==="	"){let s=4-t%4;o+=" ".repeat(s),t+=s}else o+=i,t++;return o}function Cc(r){let e,t=!1;return r.map(o=>{if(t)return o;let{depth:i,expanded:s,keptIndent:a,content:c}=qc(o,e?.depth??1/0);if(e?.depth!==i&&(e=void 0),e){let f=I.blockquoteFenceClose.exec(c)?.[1];return!f||f[0]!==e.marker[0]||f.length<e.marker.length?a:(e=void 0,s)}if(t=I.blockquoteListItemStart.test(c),t)return o;let l=I.blockquoteFenceOpen.exec(c)?.[1];return l&&(e={marker:l,depth:i}),s}).join(`
`)}function qc(r,e){let t=0,o=0,i=0,s=0,a="";for(;i<e;){let h=t,b=o;for(;r[h]===" "||r[h]==="	";)b+=Rn(r[h],b),h++;if(r[h]!==">"||b-s>3)break;a+=" ".repeat(b-o)+">",i++,t=h+1,o=b+1,s=r[t]===" "||r[t]==="	"?o+1:o}if(i===0)return{depth:i,expanded:r,keptIndent:r,content:r};let c="",l="";for(;(r[t]===" "||r[t]==="	")&&o<s+4;){let h=Rn(r[t],o);c+=" ".repeat(h),l+=o<s&&h>1?" ".repeat(h):r[t],o+=h,t++}let f=r.slice(t);return{depth:i,expanded:a+c+f,keptIndent:a+l+f,content:" ".repeat(Math.max(0,o-s))+f}}function Rn(r,e){return r==="	"?4-e%4:1}function $c(r,e){let t="";for(let o=0;o<r.length;o++){if(r[o]==="`"){let i=e.inline.code.exec(r.slice(o));if(i){t+=i[0],o+=i[0].length-1;continue}}if(r[o]==="\\"&&(r[o+1]==="["||r[o+1]==="]")){t+=r[o+1],o++;continue}t+=r[o]}return t}function zn(r,e,t,o,i){let s=e.href,a=e.title||null,c=$c(r[1],i),l=r[0].charAt(0)==="!",f=o.state.inLink,h=o.state.linkEmitted,b=o.state.inRawBlock;o.state.inLink=!0,o.state.linkEmitted=!1;let _=o.inlineTokens(c),x=o.state.linkEmitted;if(o.state.linkEmitted=h,o.state.inLink=f,!l){if(x){o.state.inRawBlock=b;return}o.state.linkEmitted=!0}return{type:l?"image":"link",raw:t,href:s,title:a,text:c,tokens:_}}function Lc(r,e,t,o){let i=r.match(t.other.indentCodeCompensation);if(i===null)return e;let s=i[1].length;return e.split(`
`).map(a=>{let c=a.match(t.other.beginningSpace);if(c===null)return a;let[l]=c,f=l.indexOf("	");if(f!==-1&&f<s){if(o)return" ".repeat(4-s)+a.slice(f+1);if(r[s]==="~")return a}return a.slice(Math.min(l.length,s))}).join(`
`)}function Pn(r,e,t,o){if(!e.includes("<"))return!1;for(let i=0;i<e.length;i++){if(e[i]==="\\"){i++;continue}if(e[i]==="`"){let c=o.inline.code.exec(e.slice(i));if(c){i+=c[0].length-1;continue}}if(e[i]!=="<")continue;let s=r.slice(t+i),a=o.inline.tag.exec(s)||o.inline.autolink.exec(s);if(a){if(a[0].length>e.length-i)return!0;i+=a[0].length-1}}return!1}var ut=class{options;rules;lexer;constructor(r){this.options=r||ht}space(r){let e=this.rules.block.newline.exec(r);if(e&&e[0].length>0)return{type:"space",raw:e[0]}}code(r){let e=this.rules.block.code.exec(r);if(e){let t=this.options.pedantic?e[0]:$n(e[0]),o=t.replace(this.rules.other.codeRemoveIndent,"");return{type:"code",raw:t,codeBlockStyle:"indented",text:o}}}fences(r){let e=this.rules.block.fences.exec(r);if(e){let t=e[0],o=Lc(t,e[3]||"",this.rules,this.lexer.state.top&&!this.lexer.state.inBlockquote);e[3]!==void 0&&(o===""||o.endsWith(`
`))&&(o+=`
`);let i=e[2];if(i){let s=0,a=i.length;for(;s<a&&(i[s]===" "||i[s]==="	");)s++;for(;a>s&&(i[a-1]===" "||i[a-1]==="	");)a--;i=i.slice(s,a).replace(this.rules.inline.anyPunctuation,"$1")}return{type:"code",raw:t,lang:i,text:o}}}heading(r){let e=this.rules.block.heading.exec(r);if(e){let t=e[2].trim();if(this.rules.other.endingHash.test(t)){let o=Oe(t,"#");(this.options.pedantic||!o||this.rules.other.endingSpaceTabChar.test(o))&&(t=o.trim())}return{type:"heading",raw:Oe(e[0],`
`),depth:e[1].length,text:t,tokens:this.lexer.inline(t)}}}hr(r){let e=this.rules.block.hr.exec(r);if(e)return{type:"hr",raw:Oe(e[0],`
`)}}blockquote(r){let e=this.rules.block.blockquote.exec(r);if(e){let t=Oe(e[0],`
`).split(`
`),o="",i="",s=[];for(;t.length>0;){let a=!1,c=[],l;for(l=0;l<t.length;l++)if(this.rules.other.blockquoteStart.test(t[l]))c.push(t[l]),a=!0;else if(!a)c.push(t[l]);else break;t=t.slice(l);let f=c.join(`
`),h=(this.lexer.state.top&&!this.lexer.state.inBlockquote&&f.includes("	")?Cc(c):f).replace(this.rules.other.blockquoteMarkerWhitespace,(z,j,E)=>E.startsWith(" ")?j+" "+E.slice(1):j+er(E,j.length)).replace(this.rules.other.blockquoteSetextReplace,`
    $1`).replace(this.rules.other.blockquoteSetextReplace2,"");o=o?`${o}
${f}`:f,i=i?`${i}
${h}`:h;let b=this.lexer.state.top,_=this.lexer.state.inBlockquote,x=this.lexer.state.lastToken;if(this.lexer.state.top=!0,this.lexer.state.inBlockquote=!0,this.lexer.blockTokens(h,s,!0),this.lexer.state.top=b,this.lexer.state.inBlockquote=_,t.length===0)break;let T=s.at(-1);if(T?.type==="code"||T?.type==="heading"||T?.type==="hr"||T?.type==="html"||T?.type==="table")break;if(T?.type==="blockquote"){let z=T,j=t.join(`
`),E=z.raw+`
`+j.replace(this.rules.other.blockquoteSetextReplace2,"");this.lexer.state.inBlockquote=!0,this.lexer.state.lastToken=s.at(-2);let C=this.blockquote(E);this.lexer.state.inBlockquote=_,this.lexer.state.lastToken=x,s[s.length-1]=C;let Q=E.substring(C.raw.length).replace(/^\n/,""),L=Q?Q.split(`
`).length:0,ne=L?t.slice(0,-L):t;if(ne.length>0&&(o=`${o}
${ne.join(`
`)}`),i=i.substring(0,i.length-z.text.length)+C.text,t=t.slice(ne.length),t.length>0&&this.rules.other.blockquoteStart.test(t[0]))continue;break}else if(T?.type==="list"){let z=T,j=z.raw+`
`+t.join(`
`);this.lexer.state.inBlockquote=!0,this.lexer.state.lastToken=s.at(-2);let E=this.list(j);this.lexer.state.top=b,this.lexer.state.inBlockquote=_,this.lexer.state.lastToken=x,s[s.length-1]=E;let C=E.raw.length>z.raw.length?j.slice(z.raw.length+1,E.raw.length).split(`
`).length:0;if(C>0){let Q=t.slice(0,C).join(`
`);o=`${o}
${Q}`,i=`${i}
${Q}`}if(t=t.slice(C),t.length>0&&!this.rules.other.blockquoteStart.test(t[0]))break;continue}}return{type:"blockquote",raw:o,tokens:s,text:i}}}list(r){let e=this.rules.block.list.exec(r);if(e){if(!this.options.pedantic&&this.lexer.state.lastToken?.type==="text"&&!this.rules.other.listInterruptsParagraph.test(r))return;let t=r,o=()=>t.length-r.length,i=e[1].trim(),s=i.length>1,a={type:"list",raw:"",ordered:s,start:s?+i.slice(0,-1):"",loose:!1,items:[]};i=s?`\\d{1,9}\\${i.slice(-1)}`:`\\${i}`,this.options.pedantic&&(i=s?i:"[*+-]");let c=this.rules.other.listItemRegex(i),l=!1;for(;r;){let _=!1,x="";if(!(e=c.exec(r))||this.rules.block.hr.test(r))break;let T=o();r=r.substring(e[0].length);let z=e[2].split(`
`,1)[0],j=e[1].length,E=this.options.pedantic?er(z,j):z.replace(this.rules.other.leadingSpaceTab,ue=>er(ue,j)),C=r.split(`
`,1)[0],Q=!E.trim(),L=0;if(this.options.pedantic?(L=2,x=E.trimStart()):Q?L=j+1:(L=E.search(this.rules.other.nonSpaceChar),L=L>4?1:L,x=E.slice(L),E=x,L+=j),Q&&this.rules.other.blankLine.test(C)&&(r=r.substring(C.length+1),_=!0),!_){let ue=this.rules.other.nextBulletRegex(L),De=this.rules.other.hrRegex(L),Z=this.rules.other.fencesBeginRegex(L),J=this.options.pedantic?this.rules.other.pedanticHeadingBeginRegex(L):this.rules.other.headingBeginRegex(L),Me=this.rules.other.htmlBeginRegex(L),Ce=this.rules.other.blockquoteBeginRegex(L),dt=!1;for(;r;){let te=r.split(`
`,1)[0],K;if(C=te,this.options.pedantic?(C=C.replace(this.rules.other.listReplaceNesting,"  "),K=C):K=C.replace(this.rules.other.leadingSpaceTab,re=>er(re)),Z.test(C)||J.test(C)||Me.test(C)||Ce.test(C)||ue.test(C)||De.test(C))break;if(K.search(this.rules.other.nonSpaceChar)>=L||!C.trim())x+=`
`+K.slice(L),dt=!1;else{if(Q)break;let re=E;if(!this.options.pedantic&&!x.includes(`
`)&&!E.includes("	")){let ce;for(;!De.test(re)&&(ce=this.rules.other.nestedBlockMarker.exec(re));)re=re.slice(ce[0].length);if(!re.trim())break}if(re.replace(this.rules.other.tabCharGlobal,"    ").search(this.rules.other.nonSpaceChar)>=4||Z.test(re)||J.test(re)||Me.test(re)||De.test(re))break;if(!this.options.pedantic&&!dt){let ce=E.replace(this.rules.other.nestedContainerMarkers,"");if(this.rules.block.fences.test(ce)||this.rules.block.heading.test(ce)||this.rules.block.hr.test(ce))break}let Tt=!this.options.pedantic&&/^ {0,3}(?:=+|-+) *$/.test(C)&&this.rules.block.lheading.test(`${E}
${C}`)?`    ${K.replace(/^ {0,3}/,"")}`:C,qe=!this.options.pedantic&&!dt&&K.startsWith("    ")?this.rules.block.list.exec(E):null;if(qe?.[2]){let ce=qe[1].length,Ne=qe[2].replace(this.rules.other.leadingSpaceTab,Or=>er(Or,ce)),Be=Ne.search(this.rules.other.nonSpaceChar);Be>0&&Be<=4&&!this.rules.other.nestedBlockMarker.test(Ne.slice(Be))&&K.search(this.rules.other.nonSpaceChar)>=ce+Be&&this.rules.other.listInterruptsParagraph.test(K.slice(ce+Be))&&(Tt=`    ${K}`)}x+=`
`+Tt,dt=!0}Q=!C.trim(),r=r.substring(te.length+1),E=K.slice(L)}}let ne=t.slice(T,o());a.loose||(l?a.loose=!0:this.rules.other.doubleBlankLine.test(ne)&&(l=!0)),a.items.push({type:"list_item",raw:ne,task:!!this.options.gfm&&this.rules.other.listIsTask.test(x),loose:!1,text:x,tokens:[]})}let f=a.items.at(-1);if(f)f.raw=f.raw.trimEnd(),f.text=f.text.trimEnd();else return;a.raw=t.slice(0,o()).trimEnd();let h=[],b=this.lexer.state.top;for(let _ of a.items)if(this.lexer.state.top=!1,h.push(this.lexer.inlineQueue.length),_.tokens=this.lexer.blockTokens(_.text,[]),!a.loose){let x=_.tokens.filter(z=>z.type==="space"),T=x.length>0&&x.some(z=>this.rules.other.anyLine.test(z.raw));a.loose=T}this.lexer.state.top=b;for(let _=0;_<a.items.length;_++){let x=a.items[_],T=x.tokens[0];if(x.task&&(T?.type==="text"||T?.type==="paragraph")){x.text=x.text.replace(this.rules.other.listReplaceTask,""),T.raw=T.raw.replace(this.rules.other.listReplaceTask,""),T.text=T.text.replace(this.rules.other.listReplaceTask,"");let z=this.lexer.inlineQueue;for(let E=h[_];E<z.length;E++)if(z[E].tokens===T.tokens){z[E].src=z[E].src.replace(this.rules.other.listReplaceTask,"");break}let j=this.rules.other.listTaskCheckbox.exec(x.raw);if(j){let E={type:"checkbox",raw:j[0]+" ",checked:j[0]!=="[ ]"};x.checked=E.checked,a.loose?x.tokens[0]&&["paragraph","text"].includes(x.tokens[0].type)&&"tokens"in x.tokens[0]&&x.tokens[0].tokens?(x.tokens[0].raw=E.raw+x.tokens[0].raw,x.tokens[0].text=E.raw+x.tokens[0].text,x.tokens[0].tokens.unshift(E)):x.tokens.unshift({type:"paragraph",raw:E.raw,text:E.raw,tokens:[E]}):x.tokens.unshift(E)}}else x.task&&(x.task=!1)}if(a.loose)for(let _ of a.items){_.loose=!0;for(let x of _.tokens)x.type==="text"&&(x.type="paragraph")}return a}}html(r){let e=this.rules.block.html.exec(r);if(e){if(this.lexer.state.lastToken?.type==="paragraph"&&!this.rules.other.htmlBeginRegex(4).test(r))return;let t=$n(e[0]);return{type:"html",block:!0,raw:t,pre:e[1]==="pre"||e[1]==="script"||e[1]==="style",text:t}}}def(r){let e=this.rules.block.def.exec(r);if(e){if(!this.rules.other.startAngleBracket.test(e[2])&&Ln(e[2],"()")!==-1)return;let t=zr(e[1],this.options.pedantic),o=e[2]?e[2].replace(this.rules.other.hrefBrackets,"$1").replace(this.rules.inline.anyPunctuation,"$1"):"",i=e[3]?e[3].substring(1,e[3].length-1).replace(this.rules.inline.anyPunctuation,"$1"):e[3];return{type:"def",tag:t,raw:Oe(e[0],`
`),href:o,title:i}}}table(r){let e,t;if(this.options.gfm&&!this.options.pedantic){let a=this.rules.other.tableHeader.exec(r);if(!a||!this.rules.other.tableDelimiter.test(a[2])||(e=zi(a[1]),t=a[2].replace(this.rules.other.tableAlignChars,"").split("|"),e.length!==t.length))return}let o=this.rules.block.table.exec(r);if(!o||!this.rules.other.tableDelimiter.test(o[2]))return;e??=zi(o[1]),t??=o[2].replace(this.rules.other.tableAlignChars,"").split("|");let i=o[3]?.trim()?o[3].replace(this.rules.other.tableRowBlankLine,"").split(`
`):[],s={type:"table",raw:Oe(o[0],`
`),header:[],align:[],rows:[]};if(e.length===t.length){for(let a of t)this.rules.other.tableAlignRight.test(a)?s.align.push("right"):this.rules.other.tableAlignCenter.test(a)?s.align.push("center"):this.rules.other.tableAlignLeft.test(a)?s.align.push("left"):s.align.push(null);for(let a=0;a<e.length;a++)s.header.push({text:e[a],tokens:this.lexer.inline(e[a]),header:!0,align:s.align[a]});for(let a of i)s.rows.push(zi(a,s.header.length).map((c,l)=>({text:c,tokens:this.lexer.inline(c),header:!1,align:s.align[l]})));return s}}lheading(r){let e=this.rules.block.lheading.exec(r);if(e){let t=e[1].trim();return{type:"heading",raw:Oe(e[0],`
`),depth:e[2].charAt(0)==="="?1:2,text:t,tokens:this.lexer.inline(t)}}}paragraph(r){let e=this.rules.block.paragraph.exec(r);if(e){let t=e[1].charAt(e[1].length-1)===`
`?e[1].slice(0,-1):e[1];return{type:"paragraph",raw:e[0],text:t,tokens:this.lexer.inline(t)}}}text(r){let e=this.rules.block.text.exec(r);if(e){let t=e[0],o=e[0],i=this.rules.other.textIndentedContinuation.exec(r.slice(t.length));return i&&(t+=i[0],o+=i[0].replace(this.rules.other.codeRemoveIndent,"")),{type:"text",raw:t,text:o,tokens:this.lexer.inline(o)}}}escape(r){if(r.charCodeAt(0)!==92)return;let e=this.rules.inline.escape.exec(r);if(e)return{type:"escape",raw:e[0],text:e[1]}}tag(r){if(r.charCodeAt(0)!==60)return;let e=this.rules.inline.tag.exec(r);if(e)return!this.lexer.state.inLink&&this.rules.other.startATag.test(e[0])?this.lexer.state.inLink=!0:this.lexer.state.inLink&&this.rules.other.endATag.test(e[0])&&(this.lexer.state.inLink=!1),!this.lexer.state.inRawBlock&&this.rules.other.startPreScriptTag.test(e[0])?this.lexer.state.inRawBlock=!0:this.lexer.state.inRawBlock&&this.rules.other.endPreScriptTag.test(e[0])&&(this.lexer.state.inRawBlock=!1),{type:"html",raw:e[0],inLink:this.lexer.state.inLink,inRawBlock:this.lexer.state.inRawBlock,block:!1,text:e[0]}}link(r){if(this.lexer.state.linkParenPossible===!1)return;let e=r.charCodeAt(0);if(e!==91&&e!==33)return;let t=this.rules.inline.link.exec(r);if(t){let o=t[0].charAt(0)==="!"?2:1;if(!this.options.pedantic&&Pn(r,t[1],o,this.rules))return;let i=t[2].trim();if(!this.options.pedantic&&this.rules.other.startAngleBracket.test(i)){if(!this.rules.other.endAngleBracket.test(i))return;let l=Oe(i.slice(0,-1),"\\");if((i.length-l.length)%2===0)return}else{let l=Ln(t[2],"()");if(l===-2)return;if(l>-1){let f=(t[0].indexOf("!")===0?5:4)+t[1].length+l;t[2]=t[2].substring(0,l),t[0]=t[0].substring(0,f).trim(),t[3]=""}}let s=Oe(t[0].slice(0,-1),"\\");if((t[0].length-s.length)%2===0)return;let a=t[2],c="";if(this.options.pedantic){let l=this.rules.other.pedanticHrefTitle.exec(a);l&&(a=l[1],c=l[3])}else c=t[3]?t[3].slice(1,-1):"";return this.options.pedantic&&(a=a.trim()),this.rules.other.startAngleBracket.test(a)&&(this.options.pedantic&&!this.rules.other.endAngleBracket.test(i)?a=a.slice(1):a=a.slice(1,-1)),zn(t,{href:a&&a.replace(this.rules.inline.anyPunctuation,"$1"),title:c&&c.replace(this.rules.inline.anyPunctuation,"$1")},t[0],this.lexer,this.rules)}}reflink(r,e){let t=r.charCodeAt(0);if(t!==91&&t!==33)return;let o;if((o=this.rules.inline.reflink.exec(r))||(o=this.rules.inline.nolink.exec(r))){let i=o[0].charAt(0)==="!"?2:1;if(!this.options.pedantic&&Pn(r,o[1],i,this.rules))return;let s=e[zr(o[2]||o[1],this.options.pedantic)];if(!s){let a=o[0].charAt(0);return{type:"text",raw:a,text:a}}return zn(o,s,o[0],this.lexer,this.rules)}}emStrong(r,e,t=""){let o=this.rules.inline.emStrongLDelim.exec(r);if(!o||!o[1]&&!o[2]&&!o[3]&&!o[4])return;let i=o[0][0],s=t===i,a=e.length-r.length,c=a;for(;!this.options.pedantic&&c>0&&e[c-1]===i;)c--;let l=[...e.slice(Math.max(0,c-2),c)].at(-1)??"",f=l==="*"||l==="_"||!!this.rules.inline.punctuation.exec(l);c<a&&(t=l);let h=c<a?f:t==="*"||t==="_"||!!this.rules.inline.punctuation.exec(t);if(o[4]&&t.match(this.rules.other.unicodeAlphaNumeric))return;let b=o[1]||o[3]||"";if(!b||!t||h){let _=[...o[0]].length-1,x,T,z=_,j=0,E=a-c+_,C=!this.options.pedantic&&!!l.trim()&&(!!b||i==="*"&&!f);if(i!=="*"&&i!=="_")return;let Q=i==="*"?this.rules.inline.emStrongRDelimAst:this.rules.inline.emStrongRDelimUnd,L=Gn(this,e,i),ne=e.length-r.length+_;if(L<ne)return;e=e.slice(-1*r.length+_);let ue=L-ne;for(Q.lastIndex=0;(o=Q.exec(e))!==null&&!(o.index>ue);){if(x=o[1]||o[2]||o[3]||o[4]||o[5]||o[6],!x)continue;T=[...x].length;let De=T>z-_;if(o[3]||o[4]){z+=T;continue}else if((o[5]||o[6]||C&&De)&&E%3&&!((E+T)%3)){if(s&&(o[5]||o[6]))break;j+=T;continue}if(z-=T,z>0)continue;T=Math.min(T,T+z+j);let Z=[...o[0]][0].length,J=r.slice(0,_+o.index+Z+T);if(Math.min(_,T)%2){let Ce=J.slice(1,-1);return{type:"em",raw:J,text:Ce,tokens:this.lexer.inlineTokens(Ce)}}let Me=J.slice(2,-2);return{type:"strong",raw:J,text:Me,tokens:this.lexer.inlineTokens(Me)}}}}codespan(r){if(r.charCodeAt(0)!==96)return;let e=this.rules.inline.code.exec(r);if(e){let t=e[2].replace(this.rules.other.newLineCharGlobal," "),o=this.rules.other.nonSpaceChar.test(t),i=this.rules.other.startingSpaceChar.test(t)&&this.rules.other.endingSpaceChar.test(t);return o&&i&&(t=t.substring(1,t.length-1)),{type:"codespan",raw:e[0],text:t}}}br(r){let e=r.charCodeAt(0);if(e!==32&&e!==92&&e!==10)return;let t=this.rules.inline.br.exec(r);if(t)return{type:"br",raw:t[0]}}del(r,e,t=""){if(r.charCodeAt(0)!==126)return;let o=this.rules.inline.delLDelim.exec(r);if(o&&(!o[1]||!t||this.rules.inline.punctuation.exec(t))){let i=[...o[0]].length-1,s,a,c=i,l=this.rules.inline.delRDelim,f=Vn(this,e),h=e.length-r.length+i;if(f<h)return;e=e.slice(-1*r.length+i);let b=f-h;for(l.lastIndex=0;(o=l.exec(e))!==null&&!(o.index>b);){if(s=o[1]||o[2]||o[3]||o[4]||o[5]||o[6],!s||(a=[...s].length,a!==i))continue;if(o[3]||o[4]){c+=a;continue}if(c-=a,c>0)continue;a=Math.min(a,a+c);let _=[...o[0]][0].length,x=r.slice(0,i+o.index+_+a),T=x.slice(i,-i);return{type:"del",raw:x,text:T,tokens:this.lexer.inlineTokens(T)}}}}autolink(r){if(r.charCodeAt(0)!==60)return;let e=this.rules.inline.autolink.exec(r);if(e){let t,o;return e[2]==="@"?(t=e[1],o="mailto:"+t):(t=e[1],o=t),{type:"link",raw:e[0],text:t,href:o,autolink:!0,tokens:[{type:"text",raw:t,text:t}]}}}url(r){let e;if(e=this.rules.inline.url.exec(r)){let t,o;if(e[2]==="@")t=e[0],o="mailto:"+t;else{let i;do i=e[0],e[0]=this.rules.inline._backpedal.exec(e[0])?.[0]??"";while(i!==e[0]);t=e[0],e[1]==="www."?o="http://"+e[0]:o=e[0]}return{type:"link",raw:e[0],text:t,href:o,autolink:!0,tokens:[{type:"text",raw:t,text:t}]}}}inlineText(r){let e=this.rules.inline.text.exec(r);if(e){let t=this.lexer.state.inRawBlock;return{type:"text",raw:e[0],text:t?e[0]:Sc(e[0]),escaped:t}}}},me=class Ii{tokens;options;state;inlineQueue;tokenizer;constructor(e){this.tokens=[],this.tokens.links=Object.create(null),this.options=e||ht,this.options.tokenizer=this.options.tokenizer||new ut,this.tokenizer=this.options.tokenizer,this.tokenizer.options=this.options,this.tokenizer.lexer=this,this.inlineQueue=[],this.state={inLink:!1,inRawBlock:!1,linkEmitted:!1,linkParenPossible:!0,top:!0,inBlockquote:!1};let t={other:I,block:Lr.normal,inline:Jt.normal};this.options.pedantic?(t.block=Lr.pedantic,t.inline=Jt.pedantic):this.options.gfm&&(t.block=Lr.gfm,this.options.breaks?t.inline=Jt.breaks:t.inline=Jt.gfm),this.tokenizer.rules=t}static get rules(){return{block:Lr,inline:Jt}}static lex(e,t){return new Ii(t).lex(e)}static lexInline(e,t){let o=new Ii(t);return e.includes("\r")&&(e=e.replace(I.carriageReturn,`
`)),o.inlineTokens(e)}lex(e){e=e.replace(I.carriageReturn,`
`),this.blockTokens(e,this.tokens);for(let t=0;t<this.inlineQueue.length;t++){let o=this.inlineQueue[t];this.state.inRawBlock=!1,this.inlineTokens(o.src,o.tokens)}return this.inlineQueue=[],this.tokens}blockTokens(e,t=[],o=!1){this.tokenizer.lexer=this;let i=this.state.lastToken;this.options.pedantic&&(e=e.replace(I.tabCharGlobal,"    ").replace(I.spaceLine,""));let s=1/0,a,c=this.options.gfm&&!this.options.pedantic&&this.tokenizer.paragraph===ut.prototype.paragraph;for(;e;){if(e.length<s)s=e.length;else{this.infiniteLoopError(e.charCodeAt(0));break}this.state.lastToken=t.at(-1);let l;if(this.options.extensions?.block?.some(h=>(l=h.call({lexer:this},e,t))?(e=e.substring(l.raw.length),t.push(l),!0):!1))continue;if(l=this.tokenizer.space(e)){e=e.substring(l.raw.length);let h=t.at(-1);l.raw.length===1&&h!==void 0?h.raw+=`
`:t.push(l);continue}if(l=this.tokenizer.code(e)){e=e.substring(l.raw.length);let h=t.at(-1);h?.type==="paragraph"||h?.type==="text"?(h.raw+=(h.raw.endsWith(`
`)?"":`
`)+l.raw,h.text+=`
`+l.text,this.inlineQueue.at(-1).src=h.text):t.push(l);continue}if(l=this.tokenizer.fences(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.heading(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.hr(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.blockquote(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.list(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.html(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.def(e)){e=e.substring(l.raw.length);let h=t.at(-1);h?.type==="paragraph"||h?.type==="text"?(h.raw+=(h.raw.endsWith(`
`)?"":`
`)+l.raw,h.text+=`
`+l.raw,this.inlineQueue.at(-1).src=h.text):(this.tokens.links[l.tag]||(this.tokens.links[l.tag]={href:l.href,title:l.title}),t.push(l));continue}if(l=this.tokenizer.table(e)){e=e.substring(l.raw.length),t.push(l);continue}if(l=this.tokenizer.lheading(e)){e=e.substring(l.raw.length),t.push(l);continue}let f=e;if(this.options.extensions?.startBlock){let h=1/0,b=e.slice(1),_;this.options.extensions.startBlock.forEach(x=>{_=x.call({lexer:this},b),typeof _=="number"&&_>=0&&(h=Math.min(h,_))}),h<1/0&&h>=0&&(f=e.substring(0,h+1))}if(this.state.top&&(l=this.tokenizer.paragraph(f))){let h=t.at(-1);(o||h===a&&c)&&h?.type==="paragraph"?(h.raw+=(h.raw.endsWith(`
`)?"":`
`)+l.raw,h.text+=`
`+l.text,this.inlineQueue.pop(),this.inlineQueue.at(-1).src=h.text,a=h):(t.push(l),a=l),o=f.length!==e.length,e=e.substring(l.raw.length);continue}if(l=this.tokenizer.text(e)){e=e.substring(l.raw.length);let h=t.at(-1);h?.type==="text"?(h.raw+=(h.raw.endsWith(`
`)?"":`
`)+l.raw,h.text+=`
`+l.text,this.inlineQueue.pop(),this.inlineQueue.at(-1).src=h.text):t.push(l);continue}if(e){this.infiniteLoopError(e.charCodeAt(0));break}}return this.state.top=!0,this.state.lastToken=i,t}inline(e,t=[]){return this.inlineQueue.push({src:e,tokens:t}),t}linkInText(e){if(!e.includes("["))return!1;let t=this.tokenizer.rules.inline.link;for(let o of e.matchAll(this.tokenizer.rules.inline.blockSkip))if(t.test(o[0])&&e.charAt(o.index-1)!=="!")return!0;for(let o of e.matchAll(this.tokenizer.rules.inline.reflinkSearch)){let i=o[0],s=i.lastIndexOf("[");if(!(i.charAt(0)==="!"||!Object.hasOwn(this.tokens.links,zr(i.slice(s+1,-1),this.options.pedantic)))&&!(s>1&&this.linkInText(i.slice(1,s-1))))return!0}return!1}inlineTokens(e,t=[]){this.tokenizer.lexer=this;let o=this.state.linkParenPossible;this.state.linkParenPossible=e.includes(")");try{return this.#t(e,t)}finally{this.state.linkParenPossible=o}}#t(e,t){let o=e.includes("*")||e.includes("_")||e.includes("~"),i=o||this.options.hooks?.emStrongMask||this.tokenizer.emStrong!==ut.prototype.emStrong||this.tokenizer.del!==ut.prototype.del?this.#i(e):e;if(!o)return this.#e(e,i,t);Ec(this.tokenizer,i);try{return this.#e(e,i,t)}finally{Tc(this.tokenizer)}}#e(e,t,o){let i=!1,s="",a=1/0;for(;e;){if(e.length<a)a=e.length;else{this.infiniteLoopError(e.charCodeAt(0));break}i||(s=""),i=!1;let c;if(this.options.extensions?.inline?.some(h=>(c=h.call({lexer:this},e,o))?(e=e.substring(c.raw.length),o.push(c),!0):!1))continue;if(c=this.tokenizer.escape(e)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.tag(e)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.link(e)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.reflink(e,this.tokens.links)){e=e.substring(c.raw.length);let h=o.at(-1);c.type==="text"&&h?.type==="text"?(h.raw+=c.raw,h.text+=c.text):o.push(c);continue}let l=e[0];if(l==="*"||l==="_"){let h=t.length-e.length;if(Gn(this.tokenizer,t,l)<=h){let b=1;for(;b<e.length&&e.charCodeAt(b)===l.charCodeAt(0);)b++;let _=e.substring(0,b),x=o.at(-1);x?.type==="text"&&!x.escaped?(x.raw+=_,x.text+=_):o.push({type:"text",raw:_,text:_,escaped:!1}),e=e.substring(b),s=l,i=!0;continue}}else if(l==="~"){let h=t.length-e.length;if(Vn(this.tokenizer,t)<=h){let b=1;for(;b<e.length&&e.charCodeAt(b)===126;)b++;let _=e.substring(0,b),x=o.at(-1);x?.type==="text"&&!x.escaped?(x.raw+=_,x.text+=_):o.push({type:"text",raw:_,text:_,escaped:!1}),e=e.substring(b),s=l,i=!0;continue}}if(c=this.tokenizer.emStrong(e,t,s)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.codespan(e)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.br(e)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.del(e,t,s)){e=e.substring(c.raw.length),o.push(c);continue}if(c=this.tokenizer.autolink(e)){e=e.substring(c.raw.length),o.push(c);continue}if(!this.state.inLink&&(c=this.tokenizer.url(e))){e=e.substring(c.raw.length),o.push(c);continue}let f=e;if(this.options.extensions?.startInline){let h=1/0,b=e.slice(1),_;this.options.extensions.startInline.forEach(x=>{_=x.call({lexer:this},b),typeof _=="number"&&_>=0&&(h=Math.min(h,_))}),h<1/0&&h>=0&&(f=e.substring(0,h+1))}if(c=this.tokenizer.inlineText(f)){e=e.substring(c.raw.length),c.raw.slice(-1)!=="_"&&(s=c.raw.slice(-1)),i=!0;let h=o.at(-1);h?.type==="text"?(h.raw+=c.raw,h.text+=c.text):o.push(c);continue}if(e){this.infiniteLoopError(e.charCodeAt(0));break}}return o}#r(e){let{blockSkip:t,tag:o,autolink:i}=this.tokenizer.rules.inline,s="",a=0,c;for(t.lastIndex=0;c=t.exec(e);){let l=c.index+(c[2]?c[2].length:0),f=c.index+c[0].length;if(e.charAt(l)==="<"){let h=e.slice(l),b=o.exec(h)||i.exec(h);if(!b){t.lastIndex=l+1;continue}f=l+b[0].length,t.lastIndex=f}s+=e.slice(a,l)+"["+"a".repeat(f-l-2)+"]",a=f}return s+e.slice(a)}#i(e){let t=e;if(this.tokens.links&&e.includes("[")){let o=this.tokenizer.rules.inline.reflinkSearch,i=s=>{let a=s.lastIndexOf("[");if(!Object.hasOwn(this.tokens.links,zr(s.slice(a+1,-1),this.options.pedantic)))return s;if(a>1&&s.charAt(0)!=="!"){let c=s.slice(1,a-1);if(this.linkInText(c))return"["+c.replace(o,i)+"]["+"a".repeat(s.length-a-2)+"]"}return"["+"a".repeat(s.length-2)+"]"};t=t.replace(o,i)}return t=t.replace(this.tokenizer.rules.inline.anyPunctuationOutsideCode,(o,i,s)=>s?"+".repeat(o.length):i?i+o.slice(i.length,-i.length).replace(/`/g,"+")+i:o),t=this.#r(t),t=this.options.hooks?.emStrongMask?.call({lexer:this},t)??t,t}infiniteLoopError(e){let t="Infinite loop on byte: "+e;if(this.options.silent)console.error(t);else throw new Error(t)}};function Oi(r,e=!1){let t;for(let o=0;o<r.length;o++){let i=r[o],s=i;if(i.type==="codespan"||i.type==="escape"||e&&i.type==="text"){let a=le(i.text,!0);a!==i.text&&(s={...i,text:a})}else if(i.type==="link"&&i.autolink){let a=le(i.text,!0),c=i.tokens,l=c&&(c.length===1&&c[0].type==="text"&&c[0].text===i.text?a!==i.text?[{...c[0],text:a}]:c:Oi(c,!0));(a!==i.text||l!==c)&&(s=l!==c?{...i,text:a,tokens:l}:{...i,text:a})}else if("tokens"in i&&i.tokens){let a=Oi(i.tokens,e);a!==i.tokens&&(s={...i,tokens:a})}s!==i?(t||(t=r.slice(0,o)),t.push(s)):t&&t.push(i)}return t||r}var Pr=class{options;parser;constructor(r){this.options=r||ht}space(r){return""}code({text:r,lang:e,escaped:t}){let o=(e||"").trim().match(I.notSpaceStart)?.[0],i=r?r.replace(I.endingNewline,"")+`
`:"";return o?'<pre><code class="language-'+le(o)+'">'+(t?i:le(i,!0))+`</code></pre>
`:"<pre><code>"+(t?i:le(i,!0))+`</code></pre>
`}blockquote({tokens:r}){return`<blockquote>
${this.parser.parse(r)}</blockquote>
`}html({text:r}){return r}def(r){return""}heading({tokens:r,depth:e}){return`<h${e}>${this.parser.parseInline(r)}</h${e}>
`}hr(r){return`<hr>
`}list(r){let e=r.ordered,t=r.start,o="";for(let a=0;a<r.items.length;a++){let c=r.items[a];o+=this.listitem(c)}let i=e?"ol":"ul",s=e&&t!==1?' start="'+t+'"':"";return"<"+i+s+`>
`+o+"</"+i+`>
`}listitem(r){return`<li>${this.parser.parse(r.tokens)}</li>
`}checkbox({checked:r}){return"<input "+(r?'checked="" ':"")+'disabled="" type="checkbox"> '}paragraph({tokens:r}){return`<p>${this.parser.parseInline(r)}</p>
`}table(r){let e="",t="";for(let i=0;i<r.header.length;i++)t+=this.tablecell(r.header[i]);e+=this.tablerow({text:t});let o="";for(let i=0;i<r.rows.length;i++){let s=r.rows[i];t="";for(let a=0;a<s.length;a++)t+=this.tablecell(s[a]);o+=this.tablerow({text:t})}return o&&(o=`<tbody>${o}</tbody>`),`<table>
<thead>
`+e+`</thead>
`+o+`</table>
`}tablerow({text:r}){return`<tr>
${r}</tr>
`}tablecell(r){let e=this.parser.parseInline(r.tokens),t=r.header?"th":"td";return(r.align?`<${t} align="${r.align}">`:`<${t}>`)+e+`</${t}>
`}strong({tokens:r}){return`<strong>${this.parser.parseInline(r)}</strong>`}em({tokens:r}){return`<em>${this.parser.parseInline(r)}</em>`}codespan({text:r}){return`<code>${le(r,!0)}</code>`}br(r){return"<br>"}del({tokens:r}){return`<del>${this.parser.parseInline(r)}</del>`}link({href:r,title:e,text:t,tokens:o,autolink:i}){let s=i?le(t,!0):this.parser.parseInline(o),a=qn(r);if(a===null)return s;r=le(a,i);let c='<a href="'+r+'"';return e&&(c+=' title="'+le(e)+'"'),c+=">"+s+"</a>",c}image({href:r,title:e,text:t,tokens:o}){o&&(t=this.parser.parseInline(Oi(o),this.parser.textRenderer));let i=qn(r);if(i===null)return le(t);r=i;let s=`<img src="${le(r)}" alt="${le(t)}"`;return e&&(s+=` title="${le(e)}"`),s+=">",s}text(r){return"tokens"in r&&r.tokens?this.parser.parseInline(r.tokens):"escaped"in r&&r.escaped?r.text:le(r.text)}},Vi=class{parser;strong({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}em({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}codespan({text:r}){return r}del({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}html({text:r}){return r}text({text:r}){return r}link({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}image({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}br(){return`
`}checkbox({raw:r}){return r}},be=class Di{options;renderer;textRenderer;constructor(e){this.options=e||ht,this.options.renderer=this.options.renderer||new Pr,this.renderer=this.options.renderer,this.renderer.options=this.options,this.renderer.parser=this,this.textRenderer=new Vi,this.textRenderer.parser=this}static parse(e,t){return new Di(t).parse(e)}static parseInline(e,t){return new Di(t).parseInline(e)}parse(e){this.renderer.parser=this;let t="";for(let o=0;o<e.length;o++){let i=e[o],s=this.options.extensions?.renderers;if(s&&Object.hasOwn(s,i.type)&&s[i.type]){let c=i,l=s[c.type].call({parser:this},c);if(l!==!1||!["space","hr","heading","code","table","blockquote","list","checkbox","html","def","paragraph","text"].includes(c.type)){t+=l===!1?"":l??"";continue}}let a=i;switch(a.type){case"space":{t+=this.renderer.space(a);break}case"hr":{t+=this.renderer.hr(a);break}case"heading":{t+=this.renderer.heading(a);break}case"code":{t+=this.renderer.code(a);break}case"table":{t+=this.renderer.table(a);break}case"blockquote":{t+=this.renderer.blockquote(a);break}case"list":{t+=this.renderer.list(a);break}case"checkbox":{t+=this.renderer.checkbox(a);break}case"html":{t+=this.renderer.html(a);break}case"def":{t+=this.renderer.def(a);break}case"paragraph":{t+=this.renderer.paragraph(a);break}case"text":{t+=this.renderer.text(a);break}default:{let c='Token with "'+a.type+'" type was not found.';if(this.options.silent)return console.error(c),"";throw new Error(c)}}}return t}parseInline(e,t=this.renderer){this.renderer.parser=this;let o="";for(let i=0;i<e.length;i++){let s=e[i],a=this.options.extensions?.renderers;if(a&&Object.hasOwn(a,s.type)&&a[s.type]){let l=a[s.type].call({parser:this},s);if(l!==!1||!["escape","html","link","image","checkbox","strong","em","codespan","br","del","text"].includes(s.type)){o+=l===!1?"":l??"";continue}}let c=s;switch(c.type){case"escape":{o+=t.text(c);break}case"html":{o+=t.html(c);break}case"link":{o+=t.link(c);break}case"image":{o+=t.image(c);break}case"checkbox":{o+=t.checkbox(c);break}case"strong":{o+=t.strong(c);break}case"em":{o+=t.em(c);break}case"codespan":{o+=t.codespan(c);break}case"br":{o+=t.br(c);break}case"del":{o+=t.del(c);break}case"text":{o+=t.text(c);break}default:{let l='Token with "'+c.type+'" type was not found.';if(this.options.silent)return console.error(l),"";throw new Error(l)}}}return o}},tr=class{options;block;constructor(r){this.options=r||ht}static passThroughHooks=new Set(["preprocess","postprocess","processAllTokens","emStrongMask"]);static passThroughHooksRespectAsync=new Set(["preprocess","postprocess","processAllTokens"]);preprocess(r){return r}postprocess(r){return r}processAllTokens(r){return r}emStrongMask(r){return r}provideLexer(r=this.block){return r?me.lex:me.lexInline}provideParser(r=this.block){return r?be.parse:be.parseInline}};function Ye(r,e){if(Array.isArray(e))for(let t=0;t<e.length;t++)r.push(e[t]);else r.push(e)}var Rc=class{defaults=Mi();options=this.setOptions;parse=this.parseMarkdown(!0);parseInline=this.parseMarkdown(!1);Parser=be;Renderer=Pr;TextRenderer=Vi;Lexer=me;Tokenizer=ut;Hooks=tr;constructor(...r){this.use(...r)}walkTokens(r,e){let t=[];for(let o of r)switch(Ye(t,e.call(this,o)),o.type){case"table":{let i=o;for(let s of i.header)Ye(t,this.walkTokens(s.tokens,e));for(let s of i.rows)for(let a of s)Ye(t,this.walkTokens(a.tokens,e));break}case"list":{let i=o;Ye(t,this.walkTokens(i.items,e));break}default:{let i=o;this.defaults.extensions?.childTokens?.[i.type]?this.defaults.extensions.childTokens[i.type].forEach(s=>{if(i[s]){let a=i[s].flat(1/0);Ye(t,this.walkTokens(a,e))}}):i.tokens&&Ye(t,this.walkTokens(i.tokens,e))}}return t}use(...r){let e=this.defaults.extensions||{renderers:Object.create(null),childTokens:Object.create(null)};return r.forEach(t=>{let o={...t};if(o.async=this.defaults.async||o.async||!1,t.extensions&&(t.extensions.forEach(i=>{if(!i.name)throw new Error("extension name required");if("renderer"in i&&i.renderer){let s=i.renderer,a=e.renderers[i.name];a?e.renderers[i.name]=function(...c){let l=s.apply(this,c);return l===!1&&(l=a.apply(this,c)),l}:e.renderers[i.name]=s}if("tokenizer"in i&&i.tokenizer){if(!i.level||i.level!=="block"&&i.level!=="inline")throw new Error("extension level must be 'block' or 'inline'");let s=e[i.level];s?s.unshift(i.tokenizer):e[i.level]=[i.tokenizer],i.start&&(i.level==="block"?e.startBlock?e.startBlock.push(i.start):e.startBlock=[i.start]:i.level==="inline"&&(e.startInline?e.startInline.push(i.start):e.startInline=[i.start]))}"childTokens"in i&&i.childTokens&&(e.childTokens[i.name]=i.childTokens)}),o.extensions=e),t.renderer){let i=this.defaults.renderer||new Pr(this.defaults);for(let s in t.renderer){if(!(s in i))throw new Error(`renderer '${s}' does not exist`);if(["options","parser"].includes(s))continue;let a=s,c=t.renderer[a];if(c===void 0)continue;let l=i[a];i[a]=(...f)=>{let h=c.apply(i,f);return h===!1&&(h=l.apply(i,f)),h===!1?"":h??""}}o.renderer=i}if(t.tokenizer){let i=this.defaults.tokenizer||new ut(this.defaults);for(let s in t.tokenizer){if(!(s in i))throw new Error(`tokenizer '${s}' does not exist`);if(["options","rules","lexer"].includes(s))continue;let a=s,c=t.tokenizer[a];if(c===void 0)continue;let l=i[a];i[a]=(...f)=>{let h=c.apply(i,f);return h===!1&&(h=l.apply(i,f)),h}}o.tokenizer=i}if(t.hooks){let i=this.defaults.hooks||new tr;for(let s in t.hooks){if(!(s in i))throw new Error(`hook '${s}' does not exist`);if(["options","block"].includes(s))continue;let a=s,c=t.hooks[a];if(c===void 0)continue;let l=i[a];tr.passThroughHooks.has(s)?i[a]=f=>{if(i.options.async&&tr.passThroughHooksRespectAsync.has(s))return(async()=>{let b=await c.call(i,f);return l.call(i,b)})();let h=c.call(i,f);return l.call(i,h)}:i[a]=(...f)=>{if(i.options.async)return(async()=>{let b=await c.apply(i,f);return b===!1&&(b=await l.apply(i,f)),b})();let h=c.apply(i,f);return h===!1&&(h=l.apply(i,f)),h}}o.hooks=i}if(t.walkTokens){let i=this.defaults.walkTokens,s=t.walkTokens;o.walkTokens=function(a){let c=[];return Ye(c,s.call(this,a)),i&&Ye(c,i.call(this,a)),c}}this.defaults={...this.defaults,...o}}),this}setOptions(r){return this.defaults={...this.defaults,...r},this}lexer(r,e){return me.lex(r,e??this.defaults)}parser(r,e){return be.parse(r,e??this.defaults)}parseMarkdown(r){return(e,t)=>{let o={...t},i={...this.defaults,...o},s=this.onError(!!i.silent,!!i.async);if(this.defaults.async===!0&&o.async===!1)return s(new Error("marked(): The async option was set to true by an extension. Remove async: false from the parse options object to return a Promise."));if(typeof e>"u"||e===null)return s(new Error("marked(): input parameter is undefined or null"));if(typeof e!="string")return s(new Error("marked(): input parameter is of type "+Object.prototype.toString.call(e)+", string expected"));if(i.hooks&&(i.hooks.options=i,i.hooks.block=r),i.async)return(async()=>{let a=i.hooks?await i.hooks.preprocess(e):e,c=await(i.hooks?await i.hooks.provideLexer(r):r?me.lex:me.lexInline)(a,i),l=i.hooks?await i.hooks.processAllTokens(c):c;i.walkTokens&&await Promise.all(this.walkTokens(l,i.walkTokens));let f=await(i.hooks?await i.hooks.provideParser(r):r?be.parse:be.parseInline)(l,i);return i.hooks?await i.hooks.postprocess(f):f})().catch(s);try{i.hooks&&(e=i.hooks.preprocess(e));let a=(i.hooks?i.hooks.provideLexer(r):r?me.lex:me.lexInline)(e,i);i.hooks&&(a=i.hooks.processAllTokens(a)),i.walkTokens&&this.walkTokens(a,i.walkTokens);let c=(i.hooks?i.hooks.provideParser(r):r?be.parse:be.parseInline)(a,i);return i.hooks&&(c=i.hooks.postprocess(c)),c}catch(a){return s(a)}}}onError(r,e){return t=>{let o=t instanceof Error?t:new Error(String(t));if(o.message+=`
Please report this to https://github.com/markedjs/marked.`,r){let i="<p>An error occurred:</p><pre>"+le(o.message+"",!0)+"</pre>";return e?Promise.resolve(i):i}if(e)return Promise.reject(o);throw o}}},pt=new Rc;function $(r,e){return pt.parse(r,e)}function zc(r,e){return pt.parseInline(r,e)}$.options=$.setOptions=function(r){return pt.setOptions(r),$.defaults=pt.defaults,In($.defaults),$};$.getDefaults=Mi;$.defaults=ht;function Pc(...r){return pt.use(...r),$.defaults=pt.defaults,In($.defaults),$}$.use=Pc;$.walkTokens=function(r,e){return pt.walkTokens(r,e)};$.parseInline=zc;$.Parser=be;$.parser=be.parse;$.Renderer=Pr;$.TextRenderer=Vi;$.Lexer=me;$.lexer=me.lex;$.Tokenizer=ut;$.Hooks=tr;$.parse=$;var yh=$.options,kh=$.setOptions,wh=$.walkTokens,Ah=$.parseInline;var Sh=be.parse,Eh=me.lex;window.renderAgentMarkdown=(r,e)=>{let t=An.sanitize($.parse(e),{RETURN_DOM_FRAGMENT:!0,FORBID_TAGS:["img","iframe","form","input","style"],FORBID_ATTR:["style","id","name"]});for(let o of t.querySelectorAll("a[href]"))/^https?:\/\//i.test(o.getAttribute("href"))?(o.target="_blank",o.rel="noopener noreferrer"):o.replaceWith(document.createTextNode(o.textContent));r.replaceChildren(t)};
/*! For license information please see conversation-components.bundle.js.LEGAL.txt */
