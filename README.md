# Rich4 Renew Save Editor

适用于开源重制项目 [iam567/rich4-renew-app](https://github.com/iam567/rich4-renew-app)（《大富翁4》重制版）的离线单机存档编辑器，基于 Python 标准库 `tkinter` 编写，零第三方依赖。

> **免责声明**
> - 本项目为社区爱好者独立开发的**非官方工具**，与 `iam567/rich4-renew-app` 作者及《大富翁4》原版权方无任何关联。
> - 本工具**仅限单机离线存档编辑与技术学习研究**，不支持也不建议用于任何联机对战模式。
> - 本仓库不包含任何原版游戏美术、音频、地图素材或真实存档文件。修改存档前请自行手动备份原文件，使用本工具产生的任何存档损坏风险由使用者自行承担。

## 适配版本与兼容性

- **已实测游戏版本**：[iam567/rich4-renew-app](https://github.com/iam567/rich4-renew-app) `v1.4.2`（存档格式 `"version": 1`）
- **向上/向下兼容**：上游 v1.x 系列存档结构基本沿用，通常可直接读取。
- **适用范围**：可视化精细修改面板针对标准规则地图（经典 12 角色、30 卡片、13 道具、12 神仙及对象池）做了完整字段联动校验；如游玩「盛世起航」「大富翁城」等特殊规则地图或后续新版本新增字段，建议结合内置的「完整 JSON 源码编辑」页与「Diff 对比」功能谨慎修改。

## 主要功能

- **角色与资金**：完整识别全部 12 位角色编号，支持修改现金、银行存款、点券（含 `uint16` 上限校验）、贷款、棋盘位置及控制参数。
- **卡片管理**：内置全部 30 张卡片分类与名称，支持增删、复制、清空，自动同步全局卡池 `modules.cards.remaining`。
- **道具管理**：适配 15 槽固定数量表（13 种有效道具 + 2 个保留槽），单种上限校验，自动同步 1~8 号道具商店供应池 `modules.tools.shopStock`。
- **附身神仙**：支持全部 12 位可附身神仙（含土地公、死神，自动排除恶犬），附加/更换/驱逐时同步联动对象池 `modules.objects.slots`、成对轮换机制以及 `luckBad / luckMoney / luckFate` 运气修正值。
- **炸弹、载具与状态**：一键安全拆除/挂载背上定时炸弹或修改剩余步数（精准联动对象池与商店库存，不误伤路面炸弹）；支持步行/机车/汽车/工程车切换、住院/坐牢/旅馆/冬眠等异常状态一键清除，以及双向解除同盟。
- **安全与源码视图**：支持保存前差异对比（Diff）、存档结构诊断、完整 JSON 源码编辑与纯文本/Gzip/Zlib 存档读写，采用原子写入防止文件截断。

## 运行与打包

环境要求：Python 3.10+（自带 `tkinter`）。

```powershell
# 运行内置回归自检
python rich4_save_editor.py --selftest

# 直接启动图形界面
python rich4_save_editor.py

# 打包为 Windows 单文件可执行程序（需先 pip install pyinstaller）
pyinstaller --onefile --windowed --name "Rich4SaveEditor" rich4_save_editor.py
```

Windows 版存档默认位于游戏目录 `Rich4.exe` 同级的 `save` 文件夹内，或通过游戏内「游戏设置 → 存档备份」导出。

## 致谢与许可

- 本项目数据结构与游戏规则参考了 [iam567/rich4-renew-app](https://github.com/iam567/rich4-renew-app) 及上游反汇编研究项目 [mytbk/rich4](https://github.com/mytbk/rich4)。
- 本项目源码以 **GNU General Public License v3.0 or later (GPL-3.0-or-later)** 协议开源，详见 [LICENSE](LICENSE)。