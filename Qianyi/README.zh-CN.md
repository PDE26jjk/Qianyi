# 牵衣 Qianyi

牵衣是一个用于服装设计与布料模拟的 Blender 插件。它给版师提供 2D 版片窗口、
缝线编辑器、参数化版片库，以及在人体上实时跑起来的布料模拟，物理部分由 CUDA
引擎计算。

本文件是 [README.md](README.md) 的中文版。

## 名字的由来

“牵衣”出自同名填词古风歌曲，也源自“稚子牵衣”这一古诗文中的常用意象。

[开发进度与演示 · B 站 @PDE26jjk](https://space.bilibili.com/8300902) · [随包示例](../README.md#first-session)

## 一次发布同时包含两个仓库

| 部分 | 是什么 | 位置 |
| --- | --- | --- |
| **Qianyi**（本仓库） | Blender 插件，要求 Blender 5.2+，GPL-3.0-or-later | <https://github.com/PDE26jjk/Qianyi> |
| **Qianyi_DP** | 模拟与几何引擎：C++20 + CUDA + pybind11，编译成 Blender 能导入的 Python 扩展模块 | <https://github.com/PDE26jjk/Qianyi_DP> |

插件本身不能模拟：它负责组装网格与缝线数据，求解由引擎完成。所以发布时两个仓库
一起发，并固定"哪个插件版本对应哪个引擎构建"。

## 运行要求

- Alpha 3面向 Windows x64、Blender 5.2 和 CPython 3.13，实测版本为
  Blender 5.2.2 LTS。更高版本需要匹配的 Python ABI。
  在 Blender 中从磁盘安装以 nvidia.zip 结尾的插件包，无需解压。包内引擎沿用 0.1.0a2。
- 首次启用时，插件启动独立的 Blender 后台进程，用临时网格验证稀疏顶点组读取。
  此后在本机复用验证结果。更换 Blender 构建后，进入
  **偏好设置 → 插件 → Qianyi → 验证顶点组读取加速** 手动复验。
  验证未通过时使用常规读取。网格写入始终使用 Blender 公开接口。
- 英伟达（NVIDIA）显卡与可用的 CUDA 驱动。引擎是 CUDA 程序，运行的不只是模拟：
  版片网格生成（点采样与三角剖分）、轮廓自交检测、缝线辅助计算也都在引擎里，
  因此没有 CUDA 设备的机器无法完成这些工作。
- `Qianyi_DP` 模块必须与本机 Blender 的 Python ABI 匹配，并且能被 Blender 的
  Python 解释器导入。
- 不引入第三方 Python 包：只使用 Blender 自带的内容（含 numpy）。

## 目前已经可用的部分

- **工程**就是 Blender 的节点树，一个 `.blend` 可以放多个工程，每个工程有自己
  的版片、缝线和面料。
- **版片**：笔绘创建，边可以是直线、三次 Bezier 或插值样条；版片可带内部线
  （开放线、闭合环、挖洞），内部线与轮廓求交后会切开 section 并标记外部分。
- **[GC Library](../docs/project-library.md)** 支持内置构件和同一文件关联多个自定义库。
  实例可以单独调参。加载前请检查并信任对应的 Python 源码。
  修改构件定义后，可以预览并批量更新当前工程内的关联实例。
- **缝线**支持一对一、自由缝纫和多对多。两侧可以跨多条边，按各自的方向和长度比例配对。
- **模拟**支持自由试衣、随动画模拟、压强、风力和面料物理参数。建议先用 PDNewton。
  [动画缓存](../docs/animation-cache.md)支持分段录制、内存或磁盘存储、回放和断点续算。
- **版片 UV**：每块版片的网格都带一层 `UVMap`，首次生成时按版片自身空间乘上
  场景的 UV Scale 作为种子，之后每次重建都从网格当前的 UV 层搬过去（包括用户在
  UV 编辑器里做过的改动）；UV 编辑器侧栏可以重置。UV 是逐顶点的，所以靠单独移动
  某个顶点的 loop 拆出的 UV 缝不会在重建后保留。
- **[qyapi](../docs/agent-api.md)** 支持直接创建或修改版片、生成参数化构件及
  [脚本试衣](../docs/agent-fitting.md)。缓存和文件写入不受 Blender 撤销保护。

### 对称编辑

选中版片，从右键菜单选 X 轴（上下）或 Y 轴（左右）对称。轴穿过应用旋转后的
轮廓包围盒中心。移到画布上预览要保留的一侧，单击确认，Esc 取消。
同时选中两侧的点时，从准备编辑的一侧按 G 移动。关闭对称可保留现有形状。
缝线模式的“镜像缝线”单独创建配对缝线。

## 路线图

下面按类别列出本插件距离一个生产级服装设计工具还差什么。`[x]` 表示已实现，
`[ ]` 表示未实现。带变更名的条目在 `openspec/changes/<名字>/` 里有完整规格。

### 1. 版片状态与物理行为

- [x] 障碍物对象参与模拟，可设碰撞层，可按帧更新顶点。
- [x] 版片可参与模拟、排除、冻结为碰撞体，或在共享面料基础上单独提高刚度。
- [ ] 把引擎已有的塑性冻结和重置功能接入编辑界面。
- [ ] 真正的刚体版片（而不是刚度倍率）。
- [ ] Bond 粘合：两块版片直接粘成一体、不走缝线（热熔胶、无缝工艺）。
- [ ] Skive 削薄：厚度沿边渐变（皮革、鞋面、厚料）。
- [ ] Post-Alpha · [Fix / Attach · Pattern-space textures](../docs/pattern-space-textures.md)
- [ ] Post-Alpha · [2D Steam · Warp / Weft](../docs/pattern-space-textures.md#steam-and-fabric-shrinkage)

### 2. 显示与视口

- [x] 版片窗口绘制：轮廓、内部线、样条点、缝线、预选高亮、纱向、轮廓自交标记。
- [x] 版片窗口显示模式：纯色、线框、网格、受力、debug ——
  `pattern-states-and-display`。
- [x] 3D 视口的受力与 debug 顶点着色，以覆盖层绘制在 Blender 自身渲染之上
  —— `pattern-states-and-display`。
- [x] 3D 视口按缝合顶点对绘制缝线，带深度 —— `pattern-states-and-display`。
- [x] 人体剪影投影到版片窗口，作为对齐参考（按工程指定集合，1:1 投影并可叠加网格，
  带缓存）—— `pattern-states-and-display`。
- [x] [点线抗锯齿、预览线宽、尺寸及缝线长度比](../docs/2d-strokes-and-measurements.md)。
  滚轮可继续放大细节，点击标题栏额外倍率复位。
- [x] 模拟服装上的逐版片 UV 层，按版片空间播种、随网格重建搬运 —— `pattern-uv`。
- [ ] 面料贴图。

### 3. 版片几何工具

- [x] 笔绘创建、插入顶点或样条点、移动、旋转、缩放、框选、删除。
- [x] 参数化矩形（`square` 构件）、带缺口版片、百褶版片、腰头；参数变化时原地
  重建并重映射缝线。
- [x] 沿弧长分割边或边链，圆角、倒角、凹圆角，以及绕轴点展开扇形。
- [x] 拖动曲线成形：抓住边上任意一点拖，曲线跟着鼠标走、两端不动。直线与贝塞尔
  只改两个手柄，样条只改已有的控制点；沿线拖动仍是直线。
- [ ] 通用圆与圆环生成器 —— `pattern-editing-toolkit`。
- [ ] 版片元素的复制与粘贴。
- [ ] 在现有二维尺寸标注上扩展人体量体与夹角工具。

### 4. 内部线

- [x] 绘制、删除、改形内部线，支持闭合环挖洞，与轮廓求交并标记外部分。
- [x] 沿内部线裁开版片，向轮廓延伸或裁剪端点，生成平行偏移线，用内部线作缝线的一侧。
- [ ] 把一串轮廓边原地转成内部线。

### 5. 褶皱与服装专用指令

- [x] 参数化百褶版片构件（顶边折成锯齿）。
- [x] 在 Entities 中设置内部线与缝线的折角、边与单侧缝线的缩短量。
  [FEM_BW](../docs/agent-api.md#folds-and-shortening) 取三条边输入的平均值调整三角形。
- [x] 随包百褶裙生成交替折线、腰头缝线和两条闭合缝线。可选的三维排布提供模拟初始姿态。
- [ ] 在已有版片上一键制作刀褶、箱褶及抽褶。
- [ ] 省道一键成型（标记、折叠、缝合）。

### 6. 缝线

- [x] 1:1 缝线，两端位置自由、可跨多条连续边，可上色，方向由点击决定。
- [x] 构件自带缝线，版片重建时按边标签与几何重映射。
- [x] 自由绘制缝线：按住沿轮廓拖出第一半（起点吸附顶点与已有半边端点），
  画第二半时吸附"与第一半等长"的位置并在预览里标出。
- [x] 半边编辑：指向一条半边时把它的两个端点绘成选择器，点中端点即拖动该端点
  增长/缩短（吸附顶点、其它半边端点、对侧半边的等长点）；端点拖过另一个端点
  时会绕着轮廓走长边，一直可以拉到接近一整圈；点中半边本体则两端一起沿轮廓
  平移、各自吸附（吸附按每个端点自己的位置算）；一次拖动一步撤销。
- [x] 两个半边无法配对（一条缝线的走查嵌在另一条里）时，把涉及的缝线标红、
  其版片不生成 mesh 且禁止开始模拟，修好后自动恢复。
- [x] 多对多缝线：每侧是一组按绘制顺序与方向的半边，按长度比例对 section
  匹配。一侧比另一侧长是正常的：泡泡袖、镶边就是这么做的，缝线按各自的比例
  匹配针脚，开启标尺可检查两侧长度和比例。
- [ ] 每条缝线自己的缝合参数（强度、针数），而不是全场景一个缝合刚度。
- [ ] 直缝以外的缝合类型：贴条、包边、折边。

### 7. 版片、复制与实例

- [x] 实例复制（联动编辑）与镜像复制。
- [ ] 原地翻转（水平、垂直、沿两点连线）—— `pattern-editing-toolkit`。
- [ ] 复制时选择是否带内部线 —— `pattern-editing-toolkit`。
- [ ] 复制选中范围内的缝线（双层裁片）—— `pattern-editing-toolkit`。
- [ ] 围绕工程轴（而不是版片自身锚点）镜像一块版片或一组版片。
- [ ] 分组：命名的一组版片一起移动、一起隐藏。

### 8. 模拟控制与环境

- [x] PDNewton 支持可修改的自由和严格预设、穿插检查、显存统计、弹簧抓取。
  严格保护可能中止不安全的步进。
- [x] 开启 PDNewton、启动时应用和自由模拟后可用褶皱笔刷。按住 Ctrl 反向，松手后布料自然回落。
- [x] Alpha 3 另有 XPBD、VBD、Explicit 和 NeDO 供实验对照。NeDO 需单独提供本地权重。
- [x] 自由模拟、跟随动画时间线模拟、帧缓存录制与回放、PC2 导出（Mesh Cache
  修改器）。
- [x] 重力、地面接触、碰撞层、3D 视口的拾取拖动。
- [x] 视口内的模拟 HUD：运行状态、求解器与帧数，以及实时速度（模拟时间/墙钟时间）。
- [x] 世界空间风速或选定的 Blender Wind 对象，支持阵风与湍流。
- [x] 版片压强以 Pa 为单位，见《鲸眠》和《极昼》。
- [ ] 人体管理：可复用的模特列表、按服装绑定人体、可撤销的换人。
- [ ] 尺寸驱动：把人体尺寸作为生成器参数的来源（目前所有参数都要手工给数值）。

### 9. 网格与拓扑

- [x] 版片网格按 granularity 从边界采样，经引擎的约束三角剖分生成。
- [ ] 四边形（或四边形为主）版片网格，需要引擎支持。
- [ ] UI 里的网格密度控制：缝线附近更密、版片内部更疏。

### 10. 读写与互操作

- [x] 工程存入 `.blend`。移机时请同时保留外部构件库与磁盘缓存。缓存覆盖与清理无法撤销。
- [x] [garment-v1](../docs/garment-v1.md) 支持原生版片和缝线数据。此版不把第三方服装工程导入列为已支持工作流。
- [x] 场景快照（`scene.json` + `scene.npz`），可在 Blender 之外复现场景。
- [ ] 版片与缝线导出为通用格式（OBJ、DXF、AAMA/ASTM、glTF 或 FBX），
  使纸样可以带到别的软件。
- [ ] 面料库与版片库的导入导出（共享素材库，而不是每个工程各一份）。
- [ ] 有文档的"快照 → 重放 → 对比"闭环。

### 11. 脚本与自动化

- [x] [qyapi](../docs/agent-api.md) 可操作工程、版片、缝线、生成器和模拟，提供接口发现、事务和编辑撤销。
- [x] 构件 API 可以脱离场景直接构建版片，便于先写构件再放进工程。
- [ ] 用于回归的"快照/重放对比"报告。
- [ ] 可选：在 `qyapi` 之上加一层 MCP，供外部 Agent 调用。

### 12. 质量、测试与文档

- [x] 版片库的纯 CPU 单元测试（`python Qianyi/patternlib/tests/run_tests.py`，
  只依赖 numpy，不需要 Blender）。
- [x] 轮廓自交检测，以及记录在 OpenSpec 变更里的缝线方向与相交探针。
- [x] [发布检查表](../docs/release-checks.md)覆盖编辑、权重、动画缓存与显示检查。
- [ ] 继续扩充不同 Blender 版本与 GPU 驱动下的交互测试。

## 开发

- 版片库测试（不需要 Blender，也不需要引擎）：

  ```bash
  python Qianyi/patternlib/tests/run_tests.py
  ```

- 版片编辑器的渲染核心测试（不需要 Blender，也不需要引擎）：

  ```bash
  python -m unittest tools.test_render_core
  ```

- 会话开关（渲染路径、状态栏帧耗时、控制台等级）：
  [docs/environment-switches.md](../docs/environment-switches.md)。

- 发布前必须通过的检查：[docs/release-checks.md](../docs/release-checks.md)。

- 翻译：`Qianyi/m17n.py` 的表沿用 MMD Tools `m17n.py` 的格式；
  `python tools/extract_ui_strings.py --write` 重新生成，`--missing` 列出还没有
  翻译的字符串。

- 设计工作用 OpenSpec 跟踪：

  ```bash
  openspec list
  openspec status --change pattern-states-and-display
  openspec validate pattern-states-and-display --strict
  ```

- 约定：代码注释与需要归档的公开文件用英文；数值计算用 numpy 向量化而不是
  Python 循环；不引入第三方 Python 依赖；本机路径与本地构建产物不出现在提交
  的文件里。

## 引用

- [内置服装预设](patternlib/components/garmentcode/__init__.py)移植了
  Maria Korosteleva 与 Olga Sorkine-Hornung 的 [GarmentCode](https://github.com/maria-korosteleva/GarmentCode)
  中的部分构件，见[论文及项目页](https://igl.ethz.ch/projects/garmentcode/)。
- 布点、约束三角剖分与布料动力学的出处见后端
  [算法与代码对照](https://github.com/PDE26jjk/Qianyi_DP/blob/main/docs/algorithm-references.md)和
  [BibTeX](https://github.com/PDE26jjk/Qianyi_DP/blob/main/docs/references.bib)。

- 编辑器的操作符与 gizmo 结构参考
  [CAD_Sketcher](https://github.com/hlorus/CAD_Sketcher)。
- 翻译方案参考
  [MMD_Tools](https://github.com/MMD-Blender/blender_mmd_tools)。

## 许可

GPL-3.0-or-later，见 [LICENSE](LICENSE)。
