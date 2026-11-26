# 折页工坊

社区手工书制作日使用两套独立的本机 JSON HTTP 服务。印前工作台保存稿件、冻结印版和试印材料。装订桌保存实收、实体贴入和完工凭据，可以在印前停机后工作。

## 运行

使用 Python 3.11 标准库。在工程根目录执行：

```sh
python3 -B check_project.py
python3 -B demo.py
```

回归入口由控制台在导出时提供。也可以用 `python3 -B -m unittest discover -s tests -t .` 直接发现同一回归套件。演示使用独立临时库，走实际 HTTP 布版、冻结、剔除、封批、停机、离线装订和重开复查。

手工办理时分别启动以下两端。两端都监听 `127.0.0.1`，可用 `--port` 指定端口。每次启动均保留已有数据库中的业务记录。

```sh
python3 -B -m press.routes press.sqlite --port 8701
python3 -B -m bind.routes desk.sqlite --port 8702
```

## 一日操作

1. 编辑从作者取得稿页。向 `POST /edition/revisions` 提交 `title` 与 `pages`，每页含 `page_id`、整数 `order` 和 `direction`。登记回传固定修订号 `revision_id`。
2. 打样员向 `POST /proof/layout` 提交 `revision_id`、`paper`、`front_direction`、`back_direction`，得到可在翻背时查看的排样 `sheets`。每个 `sheets` 条目含从 1 开始的 `folio` 和 `faces`。每个 `faces` 条目含 `face`、`observed`、`page_id`、`ink_direction`。
3. 将排样结果作为 `POST /proof/freeze` 请求，也可先据实际格位修改 `sheets`。通过时回传 `plate_id`、`layout` 和 `proof`，冲突时回传 `proof_conflict` 及按读序排列的冲突。用 `GET /proof/plates?id=版号` 查原印版。
4. 试印员向 `POST /press/sheets` 登记一张实际试印纸，提供 `batch_id`、`plate_id`、`sheet_id`、`folio`、正面图样标识 `imprint` 和 `halves`。每件实际已裁出的 `halves` 条目含 `half_id`、`cut`、`origin`、`marks`、`directions`。`origin` 是操作者可看懂的实物出处；图样相同的纸仍各有实物号。每张纸可以只登记已实际取得的一个裁件。版号、纸号、半张号、裁位由各自记录固定。
5. 用 `POST /press/rejections` 提交 `batch_id`、`sheet_id`、`reason` 剔除坏纸。`GET /press/batches?id=批号` 查原材料、剔除事实及封批状态。
6. 向 `POST /press/packages` 提交 `batch_id`。有完整拼法才封批并返回固定装订包。`GET /press/packages?id=批号` 或重复原封批请求可以读取该包。封批后不再登记或剔除纸张。
7. 印前停机后，在装订桌向 `POST /binding/intakes` 提交 `batch_id` 与完整 `package`。回传 `intake_id` 和实收快照，`GET /binding/intakes?id=实收号` 可以读回。完全相同的批次来件可领回同一实收号。向 `POST /binding/jobs` 提交 `intake_id`、`job_id`，以该实收开始一册。每份实收供一册使用。同号同实收重办可读回原册。
8. 每贴一次，向 `POST /binding/placements` 提交 `job_id`、`half_id` 和 `direction`。回传 `placement` 与册状态。`GET /binding/jobs?id=册号` 查既有实际动作。状态依次为 `open`、`partial`、`ready`、`sealed`。
9. 向 `POST /handoff/receipts` 提交 `job_id` 申请完工。`GET /handoff/receipts?id=完工号` 按号领回固定凭据。再次申请同一已封册时回传原凭据。`halves` 保留实贴顺序，逐件列出方向、批次、印版、纸号、纸型联次 `folio`、裁位、图样和出处。

## 校样和拼配口径

稿页按唯一整数 `order` 升序，数值无需连续。稿件的页数为正，双联纸型按每四页一张布位。每一联从物理左半开始，再读右半，每半张先读正面再读背面。`long-edge` 翻背后观察左右与实体左右相反，且背面印向转半圈。`short-edge` 保持观察左右及背面印向。正面观察与实体左右一致。`upright` 和 `turned` 表示相对当前参考面直放及转半圈。校样比较稿页展读方向和归一后印向。以 `examples/day.json` 为例，长边翻背时观察左背放页 `p4`，观察右背放 `p2`，实体展开按 `p1,p2,p3,p4` 阅读。缺格、重复格或无法解释的方向均退回。

装订方向使用同样的两个具名值，并相对于现场底座。已校样折件的两端联号按照实物标记记为 `marks: [进入端, 接出端]`。`directions` 是该裁件可采用的底座方向。直放使用登记顺序，转半圈则互换两端。完整拼法以印版的实体联次和裁位确定各槽位，每件实物用一次，相邻槽位按实际方向使前件接出端等于后件进入端。整册最外侧的两端没有邻件。联号作字符串精确比较。正面图样标识只供追溯。

装订包版本为 `1`。它包含 `batch_id`、`plate_id`、有序 `slots`、实物 `materials` 和按相邻槽位排列的 `joins`。槽位名形如 `1-left` 和 `1-right`。每条接续形如 `[["A-L","upright"],["A-R","upright"]]`，表示边界两侧一对可以相接的定向实物。从首槽位到末槽位的整条接续才构成可装订的一册。半张由已经印在其上的内容和物理裁位限定在一个槽位。固定包只包含装订需要的关系和试印出处，原排样、稿页和原始联号留在印前。

所有成功请求回传 HTTP 200 和 JSON。错误对象含 `error` 与 `message`，有校样冲突时还含 `details`。请求格式错误为 400，未知对象为 404，字段或来件有误为 422，当前状态或拼配不允许为 409。实贴拒绝不改动原动作。完工未获批准时保留开放状态和已经实贴的事实。完工写入失败时册状态与凭据一并回滚。两个服务使用各自的 SQLite 库，现场请求只读现场实收和现场记录。
