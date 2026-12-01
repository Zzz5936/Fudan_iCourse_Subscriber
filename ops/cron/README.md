# 可靠的定时触发

`iCourse Check` 的定时入口是 GitHub Actions 的 `on: schedule`，但它在这个 fork 上**只是尽力而为**：

| 时间 | 现象 |
|---|---|
| 2026-11-21 19:44 → 11-26 11:02 | 111 小时没有任何运行被创建 |
| 2026-11-28 11:07 → 12-01 | 又是 3 天多没有触发 |
| 常态 | cron 写的是每小时，实际 3~10 小时才跑一次，且从不在 `:36` |

GitHub 的调度器在负载高时会延迟甚至**直接丢弃**排队的定时任务，仓库里没有任何代码能把它修好。下面三种方案都不需要一台常开的机器，任选其一。

> 三者都可以和保留在 `check.yml` 里的 `schedule` 共存：`concurrency: icourse-data` 会串行化，不会重复发信。但同时开多个外部源只会多消耗运行时间（无新回放时一次 3 分钟就退出）。

## 方案 A：Cloudflare Worker（推荐，免费，纯代码）

Cloudflare 的 Cron Trigger 独立于 GitHub 调度器，按分钟级准点触发，免费额度远超需求。

1. **建一个 fine-grained PAT**：GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens
   - Repository access：**Only select repositories** → 勾选 `Fudan_iCourse_Subscriber`
   - Permissions → Repository permissions → **Actions: Read and write**（其余留 No access）
   - 设一个过期时间，生成后复制 token

2. **建 Worker**：Cloudflare Dashboard → Workers & Pages → Create → Worker
   - 把 [`cloudflare-worker.js`](cloudflare-worker.js) 整个文件粘贴进去 → Deploy

3. **配置变量**：Worker → Settings → Variables and Secrets
   | 名称 | 类型 | 值 |
   |---|---|---|
   | `GITHUB_TOKEN` | Secret | 第 1 步的 PAT |
   | `REPO` | Text | `Zzz5936/Fudan_iCourse_Subscriber` |
   | `WORKFLOW_FILE` | Text | `check.yml` |
   | `BRANCH` | Text | `main` |

4. **配置定时**：Worker → Settings → Triggers → Cron Triggers → Add
   ```
   36 * * * *
   ```
   （Cloudflare 的 cron 用 UTC，与 `check.yml` 里原来的 `36 * * * *` 对齐）

5. **验证**：浏览器打开 Worker 的 URL，看到 `dispatch ok (204)` 即成功，同时 Actions 里会立刻出现一次新的运行。

## 方案 B：用另一个「非 fork」仓库的 schedule 转发（只用 GitHub，无第三方）

fork 仓库的定时任务优先级低，普通仓库的 `schedule` 通常正常。在你自己的非 fork 仓库（例如 `Zzz5936.github.io`）里加一个 workflow：

```yaml
name: Dispatch iCourse Check
on:
  schedule:
    - cron: "36 * * * *"
  workflow_dispatch:

jobs:
  dispatch:
    runs-on: ubuntu-latest
    steps:
      - name: Trigger
        env:
          TOKEN: ${{ secrets.ICOURSE_PAT }}
        run: |
          curl -sS -X POST \
            -H "Authorization: Bearer $TOKEN" \
            -H "Accept: application/vnd.github+json" \
            https://api.github.com/repos/Zzz5936/Fudan_iCourse_Subscriber/actions/workflows/check.yml/dispatches \
            -d '{"ref":"main"}'
```

在该仓库加上 secret `ICOURSE_PAT`（同样用 fine-grained PAT，只授权 `Fudan_iCourse_Subscriber` 的 Actions: write）。

## 方案 C：免费 HTTP cron 服务（零代码）

cron-job.org / easycron 之类，每小时 POST 一次。需要把 PAT 交给第三方服务，**安全性不如 A/B**，仅在不想注册 Cloudflare 时考虑。

请求等价于：

```bash
curl -X POST \
  -H "Authorization: Bearer $PAT" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/Zzz5936/Fudan_iCourse_Subscriber/actions/workflows/check.yml/dispatches \
  -d '{"ref":"main"}'
```

## 附：失败邮件的来源

GitHub 会给「失败的运行」发邮件。之前那批失败邮件**不是真的跑了 30 天**，而是这些运行一直卡在「workflow file may be malicious，等待 Approve」的 `action_required` 状态，**30 天后被 GitHub 判定过期并标记为 failure**，于是补发了一封失败邮件。

判断方法：运行列表里耗时显示 `30d 1h ...` 的就是这类。它们已经在 2026-12-01 全部删除，不会再有过期邮件。

以后只要改动 `.github/workflows/*.yml`，这个审批关卡会再次出现一次——**合并后立刻手动 Run 一次**（`workflow_dispatch` 不需要审批，而且会让该版本的 workflow 被记为已批准），就可以避免堆积成待审批状态。
