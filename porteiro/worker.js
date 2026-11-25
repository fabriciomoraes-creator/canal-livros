// "Porteiro" do canal (Cloudflare Workers, plano grátis).
// A cada minuto: se você mandou algo no Telegram (comando ou botão), acorda o robô no GitHub na hora.
// Também faz o papel do relógio: leituras a cada 2 h e a produção da madrugada.

const HORARIOS_TICK = ["10:05", "12:05", "14:05", "16:05", "18:05", "20:05", "22:05", "23:05", "00:05", "02:05"]; // UTC
const HORARIO_PRODUCAO = "05:10"; // UTC = 02:10 em Brasília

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
  if (!r.ok) console.log("falha ao acordar o robô", r.status, await r.text());
  return r.status;
}

async function roboOcupadoComTick(env) {
  // já existe uma leitura do Telegram rodando ou na fila? (evita acordar duas vezes)
  for (const status of ["queued", "in_progress"]) {
    const r = await gh(env, `/actions/workflows/canal.yml/runs?status=${status}&per_page=5`);
    if (!r.ok) continue;
    const j = await r.json();
    const recentes = (j.workflow_runs || []).filter(w => Date.now() - Date.parse(w.created_at) < 4 * 60 * 1000);
    if (recentes.length) return true;
  }
  return false;
}

async function verTelegram(env) {
  const r = await fetch(`https://api.telegram.org/bot${env.TG_TOKEN}/getUpdates?timeout=0&limit=20`);
  if (!r.ok) { console.log("telegram", r.status, await r.text()); return 0; }
  const j = await r.json();
  const novos = j.result || [];
  // responde os botões na hora ("Recebido!"), sem consumir as mensagens (o robô lê depois)
  for (const u of novos) {
    if (u.callback_query) {
      await fetch(`https://api.telegram.org/bot${env.TG_TOKEN}/answerCallbackQuery`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ callback_query_id: u.callback_query.id, text: "✅ Recebido! Processando..." }),
      });
    }
  }
  return novos.length;
}

async function anotar(env, obj) {
  if (env.DIARIO) { try { await env.DIARIO.put("ultimo", JSON.stringify({ ...obj, em: new Date().toISOString() })); } catch (e) {} }
}

async function rodada(env, scheduledTime) {
  const d = new Date(scheduledTime);
  const hm = d.toISOString().slice(11, 16);
  if (hm === HORARIO_PRODUCAO) return { hm, fez: "produção", gh: await acordar(env, "produzir-agora") };
  if (HORARIOS_TICK.includes(hm)) return { hm, fez: "leitura do horário", gh: await acordar(env, "tick") };
  const pendentes = await verTelegram(env);
  if (pendentes > 0 && !(await roboOcupadoComTick(env))) return { hm, pendentes, fez: "acordou pelo Telegram", gh: await acordar(env, "tick") };
  return { hm, pendentes, fez: "nada" };
}

export default {
  async scheduled(evento, env, ctx) {
    try {
      await anotar(env, await rodada(env, evento.scheduledTime));
    } catch (e) {
      await anotar(env, { erro: String(e && e.stack || e) });
      throw e;
    }
  },
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/teste") {
      const pendentes = await verTelegram(env);
      const ocupado = await roboOcupadoComTick(env);
      const wf = await gh(env, "/actions/workflows/canal.yml");
      let acordou = null;
      if (url.searchParams.get("acordar") === "1") acordou = await acordar(env, "tick");
      return Response.json({ pendentes_no_telegram: pendentes, robo_ocupado: ocupado,
                             github_ve_o_robo: wf.status, acordou, repo: env.REPO,
                             tem_tg: !!env.TG_TOKEN, tem_gh: !!env.GH_TOKEN,
                             ultima_rodada_do_relogio: env.DIARIO ? await env.DIARIO.get("ultimo") : "sem diário" });
    }
    return new Response("Porteiro do Livros em Cena funcionando ✅", { headers: { "content-type": "text/plain; charset=utf-8" } });
  },
};
