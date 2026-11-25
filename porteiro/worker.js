// "Porteiro" do canal (Cloudflare Workers, plano grátis).
// O Telegram avisa o porteiro NA HORA em que você manda algo (webhook). O porteiro:
//  1) responde "Recebido!" nos botões, 2) guarda a mensagem num diário (KV),
//  3) acorda o robô no GitHub. O robô depois busca as mensagens guardadas aqui.

async function gh(env, caminho, opcoes = {}) {
  return fetch(`https://api.github.com/repos/${env.REPO}${caminho}`, {
    ...opcoes,
    headers: { "Authorization": `Bearer ${env.GH_TOKEN}`, "Accept": "application/vnd.github+json",
               "User-Agent": "porteiro-livros-em-cena", "Content-Type": "application/json" },
  });
}

async function acordar(env, acao) {
  const r = await gh(env, "/actions/workflows/canal.yml/dispatches",
    { method: "POST", body: JSON.stringify({ ref: "main", inputs: { acao } }) });
  return r.status;
}

async function roboAcordadoAgora(env) {
  for (const status of ["queued", "in_progress"]) {
    const r = await gh(env, `/actions/workflows/canal.yml/runs?status=${status}&per_page=5`);
    if (!r.ok) continue;
    const j = await r.json();
    // uma leitura que ainda não começou (na fila) ou começou há menos de 40 s ainda vai pegar a mensagem
    const servem = (j.workflow_runs || []).filter(w => {
      const idade = Date.now() - Date.parse(w.run_started_at || w.created_at);
      return status === "queued" || idade < 40 * 1000;
    });
    if (servem.length) return true;
  }
  return false;
}

async function chaveSecreta(env) {
  const dig = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("porteiro:" + env.TG_TOKEN));
  return [...new Uint8Array(dig)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 40);
}

async function listarGuardadas(env) {
  const lista = await env.DIARIO.list({ prefix: "u:" });
  const ups = [];
  for (const k of lista.keys) {
    const v = await env.DIARIO.get(k.name);
    if (v) ups.push(JSON.parse(v));
  }
  return ups.sort((a, b) => a.update_id - b.update_id);
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const chave = await chaveSecreta(env);

    // 1) o Telegram entregando uma mensagem/botão
    if (url.pathname === "/telegram" && req.method === "POST") {
      if (req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== chave) return new Response("não", { status: 403 });
      const u = await req.json();
      await env.DIARIO.put(`u:${String(u.update_id).padStart(12, "0")}`, JSON.stringify(u), { expirationTtl: 7 * 86400 });
      if (u.callback_query) {
        ctx.waitUntil(fetch(`https://api.telegram.org/bot${env.TG_TOKEN}/answerCallbackQuery`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ callback_query_id: u.callback_query.id, text: "✅ Recebido! Processando..." }),
        }));
      }
      ctx.waitUntil((async () => { if (!(await roboAcordadoAgora(env))) await acordar(env, "tick"); })());
      return new Response("ok");
    }

    // 2) o robô buscando / confirmando as mensagens guardadas
    if (req.headers.get("X-Chave") === chave) {
      if (url.pathname === "/novidades") return Response.json(await listarGuardadas(env));
      if (url.pathname === "/confirmar" && req.method === "POST") {
        const { ate } = await req.json();
        for (const u of await listarGuardadas(env)) {
          if (u.update_id <= ate) await env.DIARIO.delete(`u:${String(u.update_id).padStart(12, "0")}`);
        }
        return Response.json({ ok: true });
      }
    }

    if (url.pathname === "/teste") {
      const wf = await gh(env, "/actions/workflows/canal.yml");
      const n = (await env.DIARIO.list({ prefix: "u:" })).keys.length;
      return Response.json({ github_ve_o_robo: wf.status, mensagens_guardadas: n, repo: env.REPO });
    }
    return new Response("Porteiro do Livros em Cena funcionando ✅", { headers: { "content-type": "text/plain; charset=utf-8" } });
  },
};
