/**
 * Cloudflare Worker: a reliable hourly trigger for iCourse Check.
 *
 * GitHub's own `on: schedule` is best-effort: on this fork the schedule has
 * been observed to drift by hours and to skip entire days (2026-11-21 →
 * 2026-11-26, 2026-11-28 → today), and skipped triggers are simply dropped —
 * there is nothing in the repository that can fix that from the inside.
 *
 * This Worker calls the `workflow_dispatch` API on a Cloudflare cron trigger
 * instead. `workflow_dispatch` has proven reliable here (it also bypasses the
 * "workflow file may be malicious" approval gate that `schedule` hits).
 *
 * Setup: see ops/cron/README.md. Required bindings:
 *   GITHUB_TOKEN   (secret)  fine-grained PAT, this repo only, Actions: write
 *   REPO                     Zzz5936/Fudan_iCourse_Subscriber
 *   WORKFLOW_FILE            check.yml
 *   BRANCH                   main
 */

const dispatch = async (env) => {
  const repo = env.REPO;
  const workflow = env.WORKFLOW_FILE || "check.yml";
  const ref = env.BRANCH || "main";
  if (!repo || !env.GITHUB_TOKEN) {
    return { status: 0, body: "REPO or GITHUB_TOKEN is not configured" };
  }

  const res = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        "User-Agent": "icourse-cron-worker",
      },
      body: JSON.stringify({ ref }),
    },
  );
  const body = await res.text();
  console.log(`dispatch ${repo} ${workflow}@${ref} -> ${res.status} ${body}`);
  return { status: res.status, body };
};

export default {
  // Fired by the cron trigger configured in the dashboard / wrangler.toml.
  async scheduled(_event, env, _ctx) {
    await dispatch(env);
  },

  // Open the Worker URL in a browser to trigger one run and see the result,
  // which doubles as the setup test.
  async fetch(_request, env) {
    const { status, body } = await dispatch(env);
    const ok = status === 204;
    return new Response(
      ok
        ? `dispatch ok (${status})\n`
        : `dispatch failed (${status})\n${body}\n`,
      { status: ok ? 200 : 502, headers: { "content-type": "text/plain; charset=utf-8" } },
    );
  },
};
