<!-- github-readme-header:start -->
<p align="center">
  <img src="./docs/dgut-bot-hero.png" width="340" alt="莞工小皮卡">
</p>
<p align="center">
  <a href="https://www.python.org/"><img src="./docs/badges/python.svg" alt="Python 3.10+"></a>
  <a href="https://www.microsoft.com/windows/"><img src="./docs/badges/windows.svg" alt="Windows"></a>
  <a href="https://github.com/23swccp/dgut-bot/releases"><img src="./docs/badges/version.svg" alt="version"></a>
  <a href="https://github.com/23swccp/dgut-bot"><img src="./docs/badges/github.svg" alt="GitHub dgut-bot"></a>
</p>
<h1 align="center">dgut-bot</h1>
<p align="center">莞工小皮卡</p>
<!-- github-readme-header:end -->

**莞工小皮卡**，东莞理工学院优学院小工具。支持课件学习、AI 答题、作业查看和课件导出，仅支持 Windows。

> **悲报：签到功能已于 2026 年 10 月 23 日停用。**

## 下载

**[下载 Windows 安装包](https://github.com/23swccp/dgut-bot/releases/latest/download/DgutBot-win-Setup-Qing-Zhi-Xia-Zai-Zhe-Ge.exe)** · [查看版本说明](https://github.com/23swccp/dgut-bot/releases/latest)

下载 `DgutBot-win-Setup-Qing-Zhi-Xia-Zai-Zhe-Ge.exe`，安装后打开即可。发布页里的其余附件供程序自动更新使用。

程序内可在“设置 → 软件更新”检查新版。旧版无法更新时，也可以重新下载安装包覆盖升级。

## 开始使用

1. 打开小皮卡，程序会自动寻找浏览器。推荐使用 Chrome 或 Microsoft Edge；找不到时，按提示选择浏览器程序。
2. **在小皮卡打开的浏览器里登录优学院**，后续操作也使用这个浏览器。
3. 回到小皮卡，选择需要的功能。刷课可直接点击扫描出的课件，导出则先勾选课程。 使用 BrowserOS neo 时，小皮卡会让 neo MCP 与小皮卡共用调试端口；如果浏览器是旧版本启动的，请关闭该浏览器后重新打开。

登录会缓存 24 小时，下次打开会先尝试恢复；学校登录状态提前失效时，重新登录即可。

在校外可点击侧边栏的“零信任 VPN”，在浏览器新标签页打开学校 WebVPN，并用学校统一认证账号登录。

### 课件学习

程序启动后默认进入“课件 → 刷课”。右侧标签切换课程，左侧章节表显示进度、学习时长、得分和学习期限，已完成的章节也可继续学习。目前一次处理一个课件。支持视频倍速、文档和 PPT 翻阅、章节切换及常见提示弹窗。

课程上方显示教材封面、进度、累计学习时间和分数。课程包含多本教材时，汇总项显示为空。

开启自动翻页时，若 PPT 显示“生成的页码信息丢失”且平台已记录当前课件完成，程序会继续到下一页。

目录扫描失败时，程序会在后台补扫失败的课程，已列出的章节可以先打开。打开课件遇到临时故障时，程序会自动重试同一章节。点“取消扫描”可结束补扫，点“退出刷课”可结束打开重试或当前任务。

开启自动处理弹窗后，遇到“检测到您有未提交成功的学习记录，是否现在恢复？”时，程序会点“取消”留在播放器，保留旧记录供稍后恢复。如果平台明确提示当前章节已过期且不再保存记录，程序会停止本次任务，在运行日志中显示原因。

刷课期间请保留原标签页。连接中断、页面暂时读不到、视频卡住或翻页失败时，程序会间隔重试。持续卡顿时会尝试重新加载当前视频或 PPT。程序不会用另一个已打开的课件代替原标签页。关闭原标签页后，请退出刷课再重新选择。

列表上方显示当前课件和进度。视频倍速可在“设置 → 刷课”调整，刷课过程记录可在侧边栏的“运行日志”查看。

![优学院课件学习页示例](./docs/course-page.png)

### AI 答题

**2026.10.25,小皮卡成功实现ai答题loop**

**反代优学院自己的 AI，让平台自带的 AI 来完成课件答题。** 支持单选、多选、判断和填空，并试验支持普通文本框或可编辑区域的简答题（真实课件待验证；与填空共用开关），从识题、生成答案到回填提交，整套流程自动完成。在当前课件内，答完一页继续学习，遇到下一份测验再次接手。

```mermaid
flowchart TD
    A[发现课件测验] --> B[读取题干、选项和题型]
    B --> C[小皮卡反代优学院 AI]
    C --> D[优学院自带 AI 生成答案]
    D --> E{答案格式校验通过?}
    E -->|是| F[自动回填、核对并提交]
    E -->|否| G[修正格式或切换可用模型]
    G -->|继续尝试| C
    G -->|临时故障| L[等待后重新核对题目]
    L --> B
    G -->|无法自动处理| H[等待人工处理]
    H -->|已完成| I
    F --> I[确认测验完成，继续处理课件]
    I --> J{遇到下一份测验?}
    J -->|是| A
    J -->|否| K[继续学习或完成当前课件]
```

支持**多模型自动切换**：在 AI 工作台指定首选模型，遇到额度耗尽或服务异常时，自动尝试其他可用模型，无需手动逐个重试。

已在调试浏览器打开课件时，可点击“开始刷当前页面”从该页启动。多个课件标签页同时打开时，请只保留目标页面。测验结果页可使用“重做当前测验并开始”，进入重做后启动刷课。

自动答题默认开启，可在“设置 → 刷课”关闭或调整题型。设置会自动保存，重启后保留；修改后需要重新启动刷课任务，当前任务仍按启动时的设置运行。

开启自动处理弹窗时，AI 答题也能关闭已识别的提示，例如“学习计时暂停”。关闭后会重新检查测验页和题目，再继续作答。

AI 可能答错，图片和公式暂不支持。程序遇到测验时才连接 AI，临时网络或服务故障会自动重试。遇到无法处理的题型或无法确认交卷结果时，程序会等待人工处理，避免重复交卷。检测到测验完成或页面已切换后继续运行。

### 作业

在“作业列表”中按课程查看待处理作业、截止时间和批阅状态，打开作业页面或查看互评任务。不想再看到的课程和作业可以归档，也可以随时恢复。切换到“写作业”可向已识别的作业输入框发送内容，也可使用字迹生成器实时预览手写风格文字，选择字体、纸张（含真实纸张照片）、断水和纸张线条断痕程度，分页下载 PNG/JPG 图片；支持用 `$x^2$` 输入行内 LaTeX 公式、用 `$$\frac{a}{b}$$` 输入独立公式，字面美元符号写作 `\$`。粘贴包含 Markdown 公式的内容时可确认转换或保留原文，支持 `$...$`、`$$...$$`、`\(...\)`、`\[...\]` 及 math/latex 代码块。公式本地排版，常用字母和数字使用所选手写字体，部分数学符号使用数学字形；过大的公式会缩小以适应页面。切换期间保留当前草稿。

### 课件导出

进入“课件 → 课件导出”选择导出内容。

勾选课程，选择需要的范围和文件类型，点击“读取目录并选择”，再导出所选内容。支持课程资源、课件、作业与互评材料，也可以只导出文档、图片或音视频。

文件保存在 `courseware/<课程名>/`，附带 Markdown 和 HTML 索引，完成后自动打开文件夹。测验题目不导出；部分视频导出需要安装 FFmpeg，失败详情可在页面查看。

界面截图使用真实组件和合成数据：[课程选择](docs/courseware-export/selection.jpg)、[导出进度](docs/courseware-export/progress.jpg)。

## 常见问题

**为什么开启答题后还是跳过了？**

先确认当前任务启动前已开启自动答题。运行中修改设置，需要停止后重新开始。测验页或题目临时读不到时，程序会持续重读，间隔逐步延长到 5 秒。恢复后会核对原题再继续；手动停止会取消等待。切页、题目变化或弹窗需要手动处理时，运行日志会显示原因。

**课程或作业列表没有更新？**

扫描结果会缓存约五分钟，点击重新扫描可以立即刷新。

**怎么下载不了安装包，或者更新失败？**

安装包和更新都从 GitHub 下载。请检查网络和系统代理，必要时使用能访问 GitHub 的网络加速器。

**出问题去哪里找日志？**

侧边栏的“运行日志”按接收顺序直接显示最近 4000 条日志原文，保留缩进和换行。切换页面时会保留已接收的日志，暂停跟随可定住当前内容。点击“导出日志”才会生成 Markdown 文件，并可点击“打开导出文件”。导出保存在应用数据目录的 `日志导出/` 文件夹中，最多包含内存保留的最近 4000 条记录。程序不再自动保存运行、签到、浏览器检测、启动器或后台服务日志；关闭程序后，未导出的记录会清空。启动服务前的检测详情可在启动窗口查看。已有日志文件会原样保留。

## 反馈与许可

遇到问题或有想法，欢迎[提交 Issue](https://github.com/23swccp/dgut-bot/issues)，也可以私信贴吧用户 **785434816**。反馈时带上程序版本、操作步骤和错误提示，方便定位。

个人项目，与学校及优学院没有官方关联。请遵守学校规定、课程要求和平台规则。

[MIT License](https://github.com/23swccp/dgut-bot/blob/main/LICENSE) · [GitHub 项目主页](https://github.com/23swccp/dgut-bot)

## 开发环境与本地运行

后端使用 Python，前端使用 React、TypeScript 和 Vite。源码运行需要 Python 3.11+ 和 Node.js 20+。

```powershell
git clone https://github.com/23swccp/dgut-bot.git
cd dgut-bot
python -m pip install -r requirements.txt
npm ci --prefix frontend
.\start.bat
```

如果您想要参与贡献:接口、代码约定和测试方式见[开发文档](./开发文档.md)。

### 从命令行运行

在项目根目录安装 Python 依赖后即可使用。运行 `python dgutctl.py --help` 查看命令，加 `--json` 可供脚本读取。新版桌面服务运行时可直接连接。独立使用时，在一个终端运行 `python dgutctl.py serve` 并保持终端开启，按 Ctrl+C 停止服务。此模式不启动助手页面或 Vite，课件仍需要调试浏览器。

另开终端，按以下顺序操作。

```powershell
python dgutctl.py login
# 完成浏览器登录后
python dgutctl.py load
python dgutctl.py course.scan
python dgutctl.py course.list
# 从 result.scan.groups[].items[] 复制 canAutoOpen 为 true 的条目 id
python dgutctl.py course.open "替换为条目id" --quiz ai
python dgutctl.py course.status
python dgutctl.py logs -f
```

- `course.open` 返回成功表示已接受请求。用 `course.list` 查看 `openPhase` 和 `openError`。已经打开课件时用 `course.start`。用 `course.stop` 停止刷课和打开重试。
- `--quiz` 可选 `ai`、`disabled`、`agent`。省略时沿用桌面设置。选择 `agent` 后需外部程序通过原有 `call quiz.*` 工具处理待答题目。指定模式只影响这一次启动。
- `logs` 显示最近 100 条原始消息，`-f` 持续跟随并在服务重启后重新连接。按 Ctrl+C 结束跟随不影响后台任务。服务退出后内存中的任务和日志会清空。
- `homework.scan` 和 `homework.status` 用于查看作业。两种扫描都可加 `--force` 刷新缓存。`review.submit` 会实际提交互评，输入文件应为带有 `drafts` 数组的 UTF-8 JSON 对象。`export.list` 查看课件目录，`export.start <courseId>` 启动导出。
