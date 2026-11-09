package sender

import "html"

// Public pages remain independent of the signed-in application and external
// assets. Titles and messages are text, never customer-authored markup.
func publicPage(title, message string, confirm bool) string {
	action := ""
	if confirm {
		action = `<form method="post"><input type="hidden" name="confirm" value="1"><button type="submit">Unsubscribe</button></form>`
	}
	return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>` + html.EscapeString(title) + `</title><style>
 *{box-sizing:border-box}body{margin:0;background:#f6f7f9;color:#17212b;font:16px/1.5 system-ui,-apple-system,sans-serif;padding:48px 16px}main{max-width:560px;margin:0 auto;padding:32px;background:#fff;border:1px solid #dee3ea;border-radius:12px;overflow-wrap:anywhere}.brand{font-weight:600;color:#52606d;margin:0 0 24px}h1{font-size:28px;line-height:1.3;margin:0 0 16px}p{margin:0 0 24px}button{background:#2457d6;color:#fff;border:1px solid #2457d6;border-radius:8px;min-height:44px;padding:10px 20px;font:inherit;cursor:pointer}button:focus{outline:3px solid #1d4ed8;outline-offset:3px}@media(max-width:400px){body{padding:24px 12px}main{padding:24px 20px}}
 </style></head><body><main><p class="brand">EDCOM · Email preferences</p><h1>` + html.EscapeString(title) + `</h1><p>` + html.EscapeString(message) + `</p>` + action + `</main></body></html>`
}
