# OpenGIS-Agent

面向地理信息空间分析与高水平专题地图制作、旨在替代传统 QGIS / ArcGIS 繁琐手动操作的开源 GIS Agent。

**简体中文** | [English](README.en.md) | [路线图与贡献指南](CONTRIBUTION_AND_NEXT_STEPS.md)

<p>
  <a href="https://github.com/zhishimian/OpenGIS-Agent/releases/latest">
    <img src="https://img.shields.io/badge/Download-Windows%20(x64%20.exe)-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Download for Windows" />
  </a>
  <a href="https://github.com/zhishimian/OpenGIS-Agent/releases/latest">
    <img src="https://img.shields.io/badge/Download-macOS%20(Apple%20Silicon%20.dmg)-000000?style=for-the-badge&logo=apple&logoColor=white" alt="Download for macOS" />
  </a>
</p>

---

## 核心能力

- **空间分析与数据核验**：覆盖矢量叠加、路网服务区与 OD 分析、栅格波段统计、地形水文与空间统计；执行前自动核验坐标系、NoData、单位量纲与拓扑关系，只读保护原始输入，数据缺失时如实说明。
- **专题地图制作**：支持区位图、分级统计图、OD 流图及科研多联复合图排版，自动处理中国标准底图、比例尺、指北针与标签避让，同步导出高分辨率 PNG 与文字可编辑矢量 SVG/PDF。
- **多引擎协同运行**：内置 GeoPython 开源空间计算栈，自动探测并按需调用本机 QGIS（`qgis_process`）与 ArcGIS Pro（`arcpy`）完成重型分析任务。

---

## 已提供的使用方式

| 交付形态 | 适用场景 | 获取与接入位置 |
| :--- | :--- | :--- |
| **独立桌面客户端（Windows / macOS）** | 零环境配置，图形化地图工作台直接交互 | [GitHub Releases](https://github.com/zhishimian/OpenGIS-Agent/releases/latest)（`setup.exe` / `portable.zip` / `arm64.dmg`） |
| **QGIS 桌面插件** | 在 QGIS 界面内联动图层树、画布范围与 Agent | [GitHub Releases](https://github.com/zhishimian/OpenGIS-Agent/releases)（`opengis_agent_qgis_plugin_*.zip`） |
| **主流 Code Agent 插件** | 在 Claude Code、Codex CLI、DeepSeek Harness (`dsh`) 中调用完整 MCP + Skills | `plugins/claude-code` / `plugins/codex` / `plugins/dsh` |
| **独立 GIS Skills 技能包** | 仅安装 9 个开放标准 `SKILL.md` 领域技能（零 MCP 依赖，任意 Agent 通用） | [gis_agent/skills](gis_agent/skills) |
| **命令行终端与本地网页工作台** | 跨平台运行（Windows / macOS / Linux）及二次开发 | `opengis` / `opengis studio` |
| **标准 STDIO MCP Server** | 接入 Cursor、Windsurf、Cline 等标准 MCP 客户端 | `python -m gis_agent.adapters.harness_mcp` |

---

## 安装与快速上手

> 兼容 DeepSeek、OpenAI 及各类 OpenAI-Compatible 模型接口。

### 1. 独立桌面端与 QGIS 插件（免写代码）

- **Windows 桌面客户端**：前往 [GitHub Releases](https://github.com/zhishimian/OpenGIS-Agent/releases/latest) 下载 `*-x64-setup.exe`（安装版）或便携版，内置独立 Python 3.12 空间计算环境；首次打开在右上角 **设置** 填入 API Key 即可拖入 `.shp / .gpkg / .geojson / .tif` 使用。
- **macOS 桌面客户端（Apple Silicon）**：前往 [GitHub Releases](https://github.com/zhishimian/OpenGIS-Agent/releases/latest) 下载 `*-arm64.dmg`，拖入「应用程序（Applications）」即可使用。首次打开若提示“已损坏”或“无法验证开发者”，在终端执行一次后重新打开：
  ```bash
  xattr -cr "/Applications/OpenGIS Studio.app"
  ```
- **QGIS 桌面插件**：下载同页面下的 `opengis_agent_qgis_plugin_v9.2.2.zip`，打开 QGIS 菜单 **插件 → 管理并安装插件 → 从 ZIP 安装** 选择该压缩包启用，即可在侧边栏联动当前工程图层与画布范围（需本地已启动 OpenGIS Studio 或 `opengis server`）。

### 2. 源码安装与 CLI / 网页工作台（Windows / macOS / Linux）

需要 Python `3.11+` 与 [uv](https://docs.astral.sh/uv/)：

```bash
git clone https://github.com/zhishimian/OpenGIS-Agent.git
cd OpenGIS-Agent
uv sync --extra cli --extra geo --extra studio

uv run --no-sync opengis         # 启动命令行交互
uv run --no-sync opengis studio  # 启动本地网页工作台
```

<details>
<summary>环境变量配置（`.env`，选填）</summary>

```env
DEEPSEEK_API_KEY=your_api_key_here
# GIS_AGENT_BASE_URL=https://api.deepseek.com
# GIS_AGENT_MODEL=deepseek-chat
# GIS_AGENT_QGIS_DIR=E:/exe/qgis                  # 可选：手工指定本机 QGIS 目录（默认自动探测 PATH 与常见盘符）
# GIS_AGENT_ARCGIS_PRO_DIR=C:/Program Files/ArcGIS/Pro  # 可选：手工指定本机 ArcGIS Pro 目录
```

</details>

### 3. 主流 Code Agent 插件安装（完整版：MCP 工具 + 9 个 GIS Skills）

完成第 2 步 `uv sync` 后，运行安装器即可把本地 GIS MCP Server 与全部 Skills 一次性挂载到对应工具（先加 `--dry-run` 可预览目标路径，不写文件）：

```bash
# 预览将要写入的目录与配置文件
uv run --no-sync python -m gis_agent.adapters.plugin_installer --host all --dry-run

# 按需选择宿主：claude / codex / dsh / all
uv run --no-sync python -m gis_agent.adapters.plugin_installer --host claude
uv run --no-sync python -m gis_agent.adapters.plugin_installer --host codex
uv run --no-sync python -m gis_agent.adapters.plugin_installer --host dsh
```

- **Claude Code**：安装至 `~/.claude/plugins/opengis-agent/`（含 `.mcp.json` 与 `skills/`），重启会话后生效。
- **Codex CLI**：同步技能至 `~/.codex/skills/` 并生成 `~/.codex/opengis.mcp.toml`，将其中 `[mcp_servers.opengis]` 段并入 `~/.codex/config.toml` 即可。
- **DeepSeek Harness (`dsh`)**：同步技能至 `~/.dsh/skills/` 并生成 `~/.dsh/opengis.cordis.patch.yml`，启动时附加 `--patch` 即可使用（详见 [plugins/dsh/README.md](plugins/dsh/README.md)）：
  ```bash
  dsh tui --patch ~/.dsh/opengis.cordis.patch.yml
  ```

### 4. 仅安装独立 GIS Skills（零 MCP 依赖，任意支持 `SKILL.md` 的 Agent 通用）

如果暂时不想配置 Python 运行时与 MCP Server，只希望让你的 Agent 获得 GIS 领域规范（坐标系保护、拓扑与路网分析、ArcGIS XML 成本模板注入、出版级制图与自检流程），可以只安装 [gis_agent/skills](gis_agent/skills) 下的 9 个标准技能文件夹：

```bash
# 使用安装器仅同步 9 个 SKILL.md 目录（不写入 MCP 配置）
uv run --no-sync python -m gis_agent.adapters.plugin_installer --host all --skills-only
```

或者直接把仓库中 `gis_agent/skills/` 下的子目录复制到对应工具的技能目录：
- Claude Code：`~/.claude/skills/`（或项目 `.claude/skills/`）
- Codex CLI：`~/.codex/skills/`
- DeepSeek Harness：`~/.dsh/skills/`
- Cursor / 其他支持 Agent Skills 的客户端：复制到项目 `.agents/skills/`

<details>
<summary>内置 9 个独立 GIS 技能清单</summary>

| 技能名称 | 核心职责 | 路径 |
| :--- | :--- | :--- |
| `gis-environment-setup` | 静默探测环境并在缺依赖时做 1 轮简洁引导 | [SKILL.md](gis_agent/skills/gis-environment-setup/SKILL.md) |
| `gis-data-io-and-staging` | 四维数据体检、只读隔离与坐标/字段校验 | [SKILL.md](gis_agent/skills/gis-data-io-and-staging/SKILL.md) |
| `gis-vector-and-network` | 投影分离、拓扑修复、多边路网与 ArcGIS Network Analyst | [SKILL.md](gis_agent/skills/gis-vector-and-network/SKILL.md) |
| `gis-raster-and-imagery` | 栅格重投影、重采样、分区统计与指数反演 | [SKILL.md](gis_agent/skills/gis-raster-and-imagery/SKILL.md) |
| `gis-terrain-and-hydrology` | DEM 填洼、坡度坡向、汇水盆地与河网提取 | [SKILL.md](gis_agent/skills/gis-terrain-and-hydrology/SKILL.md) |
| `gis-spatial-statistics` | Moran's I、热点分析、空间权重与克里金插值 | [SKILL.md](gis_agent/skills/gis-spatial-statistics/SKILL.md) |
| `gis-color-design` | 分级色彩映射、感知均匀色带与色盲友好配色 | [SKILL.md](gis_agent/skills/gis-color-design/SKILL.md) |
| `gis-cartography` | 中国标准底图、多联排版、比例尺/指北针与矢量导出 | [SKILL.md](gis_agent/skills/gis-cartography/SKILL.md) |
| `gis-verification` | 交叉验证、物理边界检查与缺陷止损规范 | [SKILL.md](gis_agent/skills/gis-verification/SKILL.md) |

</details>

<details>
<summary>5. 其他标准 MCP 客户端（Cursor / Windsurf / Cline）JSON 配置示例</summary>

```json
{
  "mcpServers": {
    "opengis": {
      "command": "/path/to/OpenGIS-Agent/.venv/bin/python",
      "args": ["-m", "gis_agent.adapters.harness_mcp", "--project", "/path/to/OpenGIS-Agent"]
    }
  }
}
```
Windows 环境请将 `command` 替换为 `.venv\\Scripts\\python.exe`（或便携版客户端目录下的 `runtime\\python.exe`）。

</details>

---

## 路线图与贡献

项目后续规划、跨平台打包进度及贡献规范详见 [路线图与贡献指南（CONTRIBUTION_AND_NEXT_STEPS.md）](CONTRIBUTION_AND_NEXT_STEPS.md)。

---

## 开源协议与第三方资源声明

- 本项目源码基于 [MIT License](LICENSE) 开源。
- 随包内置的第三方字体（如 `Source Serif 4`、`LXGW WenKai` 遵循 SIL OFL-1.1；`MiSans` 遵循小米字体免费商用许可）及测试/示例地理数据均遵循其各自原授权协议。

