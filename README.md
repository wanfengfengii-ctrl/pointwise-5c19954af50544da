# 合奏教室伴奏服务

教师保存练习草稿并冻结可奏的课谱。助教按冻结号发行两席分谱，甲席 `A` 和乙席 `B` 领取后开练。现场监看显示软件伴奏器正在维持的音高，收场后可以按原编号领取实际起停记录。整个流程使用 Python 3.11 标准库与本机 SQLite。

## 运行

```sh
python3 -B check_project.py
python3 -B demo.py
python3 -B seed.py --db rehearsal.sqlite3
python3 -B -m review.http --db rehearsal.sqlite3 --port 8000
```

`check_project.py` 由控制台在导出工程时提供。在独立源码副本中也可用 `python3 -B -m unittest discover` 执行 `tests` 包内的同一套业务回归。`demo.py` 在临时库和本机临时端口完成演练并打印逐步响音及实录。`seed.py` 返回样例草稿、修订和发行号，供后续 HTTP 领取。重复初始化只取回原结果，保留用户对草稿的编辑、领取和历次演练。如果首次初始化前已占用保留的草稿名 `ensemble-lesson`，初始化返回冲突并保留该草稿。

## JSON HTTP

服务默认监听 `127.0.0.1:8000`。POST 请求使用 JSON 对象。成功返回 HTTP 200 和结果对象，业务拒绝返回 `{"error":{"code":"错误码","message":"说明"}}`。编号为正整数，`draft_id` 与 `press_id` 是 1 至 128 字符的非空字符串。席号为 `A` 或 `B`，动作 `action` 为 `down` 或 `up`。

| 方法及路径 | 请求字段 | 返回内容 |
| --- | --- | --- |
| POST `/drafts` | `draft_id`, `ranges`, `notes` | 当前草稿。可保存尚待校验的谱面。 |
| POST `/freeze` | `draft_id`，或 `draft_id`, `ranges`, `notes` | 冻结修订号、草稿出处、核对后的两席音域及有序音符。三字段方式原子保存并冻结。 |
| POST `/issue` | `revision_id` | `release_id`、修订号和两份固定 `parts`。 |
| POST `/claim` | `release_id`, `seat` | `claim_id`、发行号、席号及固定 `part`。 |
| POST `/open` | `parts`，其中有两个 `{release_id, seat}` 对象 | `round_id`、发行号及 `phase`。 |
| POST `/key` | `round_id`, `seat`, `press_id`, `pitch`, `action` | 原动作参数、`sequence`、`sounding` 和该次 `edges`。 |
| POST `/pedal` | `round_id`, `action` | 场次、`down`、`sequence`、`sounding` 和该次 `edges`。 |
| GET `/monitor?round_id=1` | 查询参数 `round_id` | 场次及按音高升序的 `sounding`。 |
| POST `/close` | `round_id` | 场次及 `replay_id`。 |
| POST `/replay` | `round_id`, `replay_id` | 场次、复盘号、首次 `claim_id` 和固定 `edges`。 |

开练另可传布尔值 `render`（默认 `false`）以启用独立扬声场；此时开练结果另带 `policy`，并新增送组、实播、核回与查实响接口。详见 `SPEAKER.md`。

草稿字段示例：

```json
{"draft_id":"lesson","ranges":{"A":[60,72],"B":[55,67]},"notes":[{"seat":"A","beat":0,"pitch":60},{"seat":"B","beat":0,"pitch":60},{"seat":"A","beat":2,"pitch":62}]}
```

拍位是非负整数，音域端点和音高是 SQLite 有符号 64 位整数。冻结添加从零开始的 `position` 以保存录入出处，同拍沿用这个顺序。分谱包含 `revision_id`、席别、`range` 和本席音符。空音符列表仍可冻结和发行。发行、领取和场次独立编号；同一冻结修订的不同发行不能混用。现场可按本席固定音域内的键位。

场次受理序从 1 开始。每次成功的新键动作或踏板请求推进一次，监看和键动作重投不推进。按次号在本场本席内使用，按下及松开各有自己的原回执。相同参数重投会返回原来的响音、边沿及受理位置，当前响音用监看查询。踏板重复请求同一位置会受理，已有的延音资格保持。边沿包含 `sequence`、同次从 1 起的 `ordinal`、`pitch`、`kind` (`start` 或 `stop`)。一次受理内的边沿按音高排列，复盘按受理序及次序返回。收场要求实体键全部松开且无响音。已收场仍可监看、复投原键动作和领取复盘。

请求字段或 JSON 格式异常返回 400。未知草稿、修订、发行、场次或复盘返回 404。草稿身份冲突、混发行、未领谱、按次冲突、未匹配松键、收场待结及对已关闭场次提交新动作返回 409。无效谱面、席别、开练分谱对或越界键位返回 422。拒绝时保留已有业务状态、受理序和历史。

## 样例与回归

C 为 60，D 为 62。双席样例用甲按 C、踩踏板、乙按 C、甲松 C、甲按 D、甲松 D、松踏板、乙松 C 的顺序，实录依次是第 1 次 C 起、第 5 次 D 起、第 6 次 D 停、第 8 次 C 停。回归同时覆盖冻结版本与原领取、混发行、错席松键、迟到重投、无踏板同音、不同踩踏时点、收场拒绝后继续及空场复领。整日测试在发声中和定稿后重开本机服务，分别核对持久现场和固定实录。
