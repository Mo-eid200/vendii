/**
 * Reading an ad in the seller's own browser, for sites that refuse VENDII's server (Cloudflare and other
 * bot protection block datacenter addresses, but show the ad to the person who posted it).
 *
 * Two ways in, both ending in the normal import preview (ownership confirmation, draft only):
 *   1. The VENDII button: a bookmarklet. On the ad's page it copies the page as the browser shows it
 *      (scripts and styles removed), opens VENDII's import page, and hands the page over with
 *      postMessage. It also copies the page to the clipboard, so VENDII can still read it if the site
 *      cuts the link between the two windows. Later VENDII may ask it for the chosen photos, which it
 *      fetches from the browser (they go through VENDII's normal upload checks).
 *   2. A saved page: the seller saves the ad (Ctrl+S, "HTML only") and uploads the file.
 *
 * The page is only parsed on the server, never fetched; nothing on the other site is changed.
 */

export const CAPTURE_READY = "vendii-capture-ready";
export const CAPTURE = "vendii-capture";
export const CAPTURE_IMAGES = "vendii-capture-images";
export const CAPTURE_IMAGES_RESULT = "vendii-capture-images-result";
export const CLIPBOARD_MARK = "VENDII-CAPTURE:v1";
/** what we send to the API: 1.5 MB of page text is far more than any ad needs */
export const MAX_CAPTURE_CHARS = 1_500_000;

export interface Captured {
  url: string;
  html: string;
}

/** The bookmarklet's code (a `javascript:` address), bound to this VENDII site and language. */
export function bookmarkletCode(origin: string, locale: string): string {
  const src = `(function(){
var V=${JSON.stringify(origin)},P=${JSON.stringify(`/${locale}/sell?import=capture`)};
if(location.origin===V){alert("VENDII: open your ad on the other site, then press this button there.");return}
var im=document.querySelectorAll("img");for(var i=0;i<im.length;i++){if(im[i].currentSrc)im[i].setAttribute("data-vendii-src",im[i].currentSrc)}
var d=document.documentElement.cloneNode(true);
for(i=0;i<im.length;i++)im[i].removeAttribute("data-vendii-src");
var x=d.querySelectorAll("script,style,noscript,iframe,svg,template,link");
for(i=0;i<x.length;i++){if(x[i].tagName==="SCRIPT"&&/ld\\+json/i.test(x[i].getAttribute("type")||""))continue;if(x[i].parentNode)x[i].parentNode.removeChild(x[i])}
var h="<!doctype html>"+d.outerHTML;if(h.length>${MAX_CAPTURE_CHARS})h=h.slice(0,${MAX_CAPTURE_CHARS});
try{navigator.clipboard.writeText(${JSON.stringify(CLIPBOARD_MARK)}+"\\n"+location.href+"\\n"+h).catch(function(){})}catch(e){}
var w=window.open(V+P,"vendii_import");
if(!w){alert("VENDII: allow pop-ups for this site, then press the button again.");return}
var s=0;
window.addEventListener("message",function(e){
if(e.origin!==V||e.source!==w||!e.data)return;
if(e.data.type===${JSON.stringify(CAPTURE_READY)}&&!s){s=1;w.postMessage({type:${JSON.stringify(CAPTURE)},v:1,url:location.href,html:h},V)}
if(e.data.type===${JSON.stringify(CAPTURE_IMAGES)}){var u=(e.data.urls||[]).slice(0,30);
Promise.all(u.map(function(a){return fetch(a,{mode:"cors",credentials:"omit"}).then(function(r){return r.ok?r.blob():null}).catch(function(){return null})}))
.then(function(b){w.postMessage({type:${JSON.stringify(CAPTURE_IMAGES_RESULT)},items:u.map(function(a,k){return{url:a,blob:b[k]&&/^image\\//.test(b[k].type)?b[k]:null}})},V)})}
});})();`;
  return "javascript:" + encodeURIComponent(src.replace(/\n/g, ""));
}

/** A message from the bookmarklet, checked: right shape, an http(s) address, a page of sane size. */
export function readCapture(data: unknown): Captured | null {
  if (!data || typeof data !== "object") return null;
  const d = data as Record<string, unknown>;
  if (d.type !== CAPTURE || typeof d.url !== "string" || typeof d.html !== "string") return null;
  if (!/^https?:\/\//i.test(d.url) || d.url.length > 2000 || d.html.length < 200) return null;
  return { url: d.url, html: d.html.slice(0, MAX_CAPTURE_CHARS) };
}

/** What the bookmarklet left on the clipboard, if that's what's there. */
export function readClipboardCapture(text: string): Captured | null {
  if (!text.startsWith(CLIPBOARD_MARK + "\n")) return null;
  const rest = text.slice(CLIPBOARD_MARK.length + 1);
  const nl = rest.indexOf("\n");
  if (nl < 0) return null;
  return readCapture({ type: CAPTURE, url: rest.slice(0, nl).trim(), html: rest.slice(nl + 1) });
}

/** The address a saved page came from: its canonical link, og:url, or the "saved from" note browsers add. */
export function savedPageUrl(html: string): string | null {
  const pick = (re: RegExp) => html.match(re)?.[1]?.trim() ?? null;
  const found =
    pick(/<link[^>]+rel=["']canonical["'][^>]*href=["']([^"']+)["']/i) ??
    pick(/<link[^>]+href=["']([^"']+)["'][^>]*rel=["']canonical["']/i) ??
    pick(/<meta[^>]+property=["']og:url["'][^>]*content=["']([^"']+)["']/i) ??
    pick(/<meta[^>]+content=["']([^"']+)["'][^>]*property=["']og:url["']/i) ??
    pick(/<!--\s*saved from url=\(\d+\)(\S+)\s*-->/i);
  return found && /^https?:\/\//i.test(found) ? found : null;
}

/** A saved page, made lighter the same way the bookmarklet does it (scripts and styles out). */
export function slimPage(html: string): string {
  return html
    .replace(/<script(?![^>]*ld\+json)[^>]*>[\s\S]*?<\/script>/gi, "")
    .replace(/<(style|noscript|svg|template)[^>]*>[\s\S]*?<\/\1>/gi, "")
    .slice(0, MAX_CAPTURE_CHARS);
}
