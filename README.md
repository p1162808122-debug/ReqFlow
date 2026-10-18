# 多智能体需求交付系统

客户使用、整改说明和最终验收记录见 [客户交付说明](docs/CUSTOMER_DELIVERY_GUIDE.md)、[改造前后逐项对照](docs/BEFORE_AFTER_COMPARISON.md) 与 [最终验收报告](docs/FINAL_ACCEPTANCE_REPORT.md)。

一个可本地运行的需求分析与技术方案交付工作台。用户从网页提交需求后，FastAPI 与 LangGraph 组织多个 Agent 完成需求分析、PRD、技术设计和质量评审；用户可以补充需求、在任务 Chat 中追问、插入变更，并控制任务暂停与恢复。

> 系统可以在单机或受控内网中实际运行，提供可审阅、可导出的产品和技术方案。交付物仍需业务与工程人员审核；本系统不会自动实现或部署客户最终业务应用。模型连接方式见 [模型配置](docs/MODEL_CONFIGURATION.md)。

## 项目能做什么

- 创建需求任务，并在后台运行工作流。
- 在网页中配置 OpenAI 兼容模型服务并实测文本、结构化输出和工具调用能力；任务绑定所选 Provider。
- 通过人工澄清补充缺失信息，审批或驳回交付结果。
- 生成结构化需求、PRD、技术设计、代码骨架建议和评审报告。
- 在任务详情中持续对话；需要变更任务时可将 Chat 消息插入安全 checkpoint。
- 暂停、恢复或取消任务，并通过质量校验和评审闸门控制交付。
- 对评审问题进行修复或回到相关步骤重新生成。
- 查看任务历史、实时进度和任务结果，并导出完整交付数据。

## 这个项目的业务需求是什么

这个仓库实现的是一个“需求分析与技术交付工作台”，而不是某个固定行业的电商、教育或审批系统。它面向需要把业务想法整理成可评审项目方案的人：用户描述想解决的问题和目标，系统把描述拆成明确的目标、用户、约束、核心功能和待确认问题，再生成 PRD、技术设计与评审意见，最后由人确认并导出。

它解决的核心业务问题是：需求通常以自然语言开始，内容可能不完整；产品功能、技术方案和验收关注点容易脱节。系统用结构化产物和评审回流把这些环节连起来，让用户能补充信息、检查功能是否落到 API 和数据设计中，并在交付前进行人工审批。

一个典型使用过程如下：

1. 产品负责人或业务人员在“创建任务”页输入目标、预期用户、核心流程和已知限制。
2. 需求分析 Agent 提取目标、约束、受众、功能和假设；信息不足时暂停并向用户提问。
3. 产品方案 Agent 将确认后的需求整理为用户故事、功能模块、用户流程、非功能需求和成功指标。
4. 技术设计 Agent 根据 PRD 提出服务划分、数据库表、API、代码骨架和技术风险。
5. 评审 Agent 检查 PRD 与技术设计的一致性和覆盖情况；有缺口时修复或退回相应环节。
6. 用户查看结果并批准或提出修改意见。批准后可导出 Markdown 和 JSON 交付物。

因此，用户输入的业务领域可以变化；页面中的“电商”“在线教育”等文字只是便于试用的示例，不代表系统只支持这些领域。当前项目负责生成、检查和导出需求交付物，不包含账号权限、支付、实际代码自动部署等产品能力。

## 工作流程

浏览器 → FastAPI API / 后台任务队列 → LangGraph 工作流 → 需求规划与评估 → PRD 和技术设计 → 质量评审与修复/回流 → 人工审批 → Markdown / JSON 交付物

1. Planner 解析需求并识别需要补充的信息；Plan Evaluator 决定继续还是进入人工澄清。
2. Solution 生成 PRD，Engineer 生成技术设计和代码骨架建议。
3. Reviewer 检查交付内容；需要修改时由 Repairer 修复，或按问题类型回到方案/工程步骤。
4. 系统等待人工审批。审批通过后导出交付物；用户反馈会从持久化工作流检查点恢复执行。

## 技术组成

| 部分 | 技术与职责 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite；创建任务、历史、进度和交付物页面 |
| API | FastAPI；任务创建、查询、反馈、结果和 SSE 进度流 |
| 工作流 | LangGraph；Agent 节点、状态传递、人工中断、评审回流和恢复 |
| 模型 | LangChain OpenAI 接口；连接 OpenAI 兼容服务 |
| 持久化 | SQLite、SQLAlchemy、LangGraph SQLite checkpoint；任务及中断状态 |
| 检索记忆 | ChromaDB；可选记忆能力，默认关闭 |

## 目录导航

| 路径 | 内容 | 建议何时阅读 |
| --- | --- | --- |
| <code>app/main.py</code> | FastAPI 应用入口、数据库初始化和后台 worker 生命周期 | 从这里了解后端如何启动 |
| <code>app/api/</code> | 任务 REST API 和 SSE 进度流 | 查找前后端接口 |
| <code>app/graph/</code> | 工作流状态、节点构建、路由和 checkpoint | 理解完整执行顺序 |
| <code>app/agents/</code> | Planner、Solution、Engineer、Reviewer 等 Agent | 查看每一步如何生成内容 |
| <code>app/schemas/</code> | 需求、PRD、技术设计和评审的数据模型 | 查找结构化输入与输出 |
| <code>app/core/</code> | 环境配置、模型接入、提示词、任务队列和日志 | 修改模型或运行配置 |
| <code>app/storage/</code>、<code>app/tools/</code> | 数据访问、记忆存储、工具和结果导出 | 追踪数据如何保存与导出 |
| <code>frontend-vue/src/</code> | 页面、组件、API composable、SSE 和状态管理 | 理解浏览器端流程 |
| <code>docs/</code> | 架构、启动、模型配置、使用及技术设计说明 | 按主题深入阅读 |

## 业务逻辑在哪些文件中构建

这里的“业务逻辑”分成两层：前端和 API 管理“需求任务”的创建、澄清、审批与查看；Agent 工作流负责把用户描述的“被规划项目”整理成产品和技术交付内容。新增具体行业的功能时，主要沿着下面的链路修改：

| 要调整的内容 | 从哪里开始 | 主要关联文件 |
| --- | --- | --- |
| 创建任务、输入需求和示例需求 | 页面入口与表单 | <code>frontend-vue/src/views/CreateTask.vue</code>、<code>frontend-vue/src/composables/useTaskApi.ts</code> |
| 需求怎么被理解、拆解和追问 | 需求分析规则与结构化结果 | <code>app/core/prompts.py</code>、<code>app/agents/planner_agent.py</code>、<code>app/schemas/requirement.py</code> |
| PRD 包含哪些业务模块和流程 | 产品方案生成及字段定义 | <code>app/agents/solution_agent.py</code>、<code>app/schemas/prd.py</code> |
| 业务功能如何映射到服务、数据表和 API | 技术方案生成及覆盖检查 | <code>app/agents/engineer_agent.py</code>、<code>app/schemas/design.py</code>、<code>app/tools/coverage_metrics.py</code> |
| 评审标准、问题修复和回流目标 | 质量评审与条件路由 | <code>app/agents/reviewer_agent.py</code>、<code>app/agents/repairer_agent.py</code>、<code>app/graph/router.py</code> |
| 澄清、审批、任务状态与结果展示 | 流程编排、API 和前端详情页 | <code>app/graph/builder.py</code>、<code>app/agents/orchestrator_agent.py</code>、<code>app/api/routes_task.py</code>、<code>frontend-vue/src/views/TaskDetail.vue</code> |
| 交付物的保存和导出格式 | 结果组装、Markdown 模板和文件导出 | <code>app/agents/orchestrator_agent.py</code>、<code>app/tools/template_tool.py</code>、<code>app/tools/export_tool.py</code> |

如果要支持一个新业务领域，建议先明确该领域的角色、目标、核心功能、业务流程、约束和验收标准，再调整需求/PRD Schema 与相应 Prompt；随后让技术设计 Schema 能表达该领域需要的服务、数据和接口，最后补充评审覆盖规则与前端展示。仅修改创建页的示例文本只会改变演示内容，不会增加新的业务能力。

## 本地启动

需要 Python 3.11、Node.js 20 或更高版本。以下命令在项目根目录执行；前后端分别运行在两个终端。

### 1. 配置后端

macOS / Linux：

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
~~~

不需要配置 `.env` 才能启动。打开网页后进入“创建任务”，填写 Provider、Base URL、模型名称和 API Key，执行能力验证并保存，再创建绑定该模型的任务。也可按 [模型配置说明](docs/MODEL_CONFIGURATION.md) 使用环境变量作为本地开发回退配置。网页保存的 Key 存在本机 SQLite 中且当前未加密；只在可信的单用户或受控内网环境使用，不要直接暴露服务到公网。

在第一个终端启动后端：

~~~bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
~~~

### 2. 启动前端

在第二个终端，从项目根目录执行：

~~~bash
cd frontend-vue
npm ci
npm run dev
~~~

打开 Vite 输出的本地地址（通常为 <code>http://127.0.0.1:5173</code>）。前端开发服务器会将 API 请求代理到本地 FastAPI 服务。

## 常用地址与接口

- 前端：<code>http://127.0.0.1:5173</code>
- 后端健康检查：<code>http://127.0.0.1:8000/health</code>
- FastAPI 接口文档：<code>http://127.0.0.1:8000/docs</code>
- 任务接口：<code>POST /tasks</code> 创建、<code>GET /tasks</code> 列表、<code>GET /tasks/{task_id}</code> 查询
- 人工反馈：<code>POST /tasks/{task_id}/feedback</code>
- Provider 检测与保存：<code>POST /providers/test</code>、<code>POST /providers</code>
- 任务内 Chat 与 Steer：<code>POST /tasks/{task_id}/chat</code>、<code>POST /tasks/{task_id}/steer</code>
- 任务控制：<code>POST /tasks/{task_id}/pause</code>、<code>resume</code>、<code>cancel</code>
- 已完成任务结果：<code>GET /tasks/{task_id}/result</code>
- 实时进度：由 SSE 路由提供，具体路径见 <code>app/api/routes_stream.py</code>

## 配置、数据与交付结果

- 网页 Provider Profile 是推荐模型配置方式；`.env.example` 仅作为环境变量回退模板。不要提交本机 `.env`。
- SQLite 任务数据、LangGraph checkpoint、可选记忆数据位于 <code>data/</code>。
- 每个任务导出的文件位于 <code>output/{task_id}/</code>，并可通过结果 API 获取完整 JSON 数据。
- RAG 记忆由 `MEMORY_ENABLED` 控制；当前模板默认开启。模型能力与存储边界见 [模型配置说明](docs/MODEL_CONFIGURATION.md)。

## 文档阅读顺序

1. [启动说明](docs/STARTUP.md)：安装依赖和启动服务。
2. [项目架构](docs/PROJECT_ARCHITECTURE.md)：模块边界、数据流和部署结构。
3. [总体设计](docs/SYSTEM_DESIGN.md)：工作流、状态和扩展点。
4. [模型配置](docs/MODEL_CONFIGURATION.md)：环境变量与模型服务设置。
5. [使用说明](docs/USAGE.md)：页面操作和交付结果。
6. [技术方案](docs/TECHNICAL_SOLUTION.md)：设计细节。
7. [客户交付说明](docs/CUSTOMER_DELIVERY_GUIDE.md)：原流程与整改后流程、演示讲解顺序和已知边界。
8. [最终验收报告](docs/FINAL_ACCEPTANCE_REPORT.md)：自动化与真实模型验收记录。

客户视频讲解建议先打开 `visuals/customer-demo/01-flow-comparison.html`：黄色表示客户原有流程，红色表示新增或加固操作，并说明增加原因。然后打开 `visuals/customer-demo/02-new-workflow-operations.html` 展示新增能力的实际操作顺序；讲解提纲见同目录的 `03-video-talk-track.md`。系统架构、Chat/Steer 调用顺序和任务生命周期图仍保留在 `visuals/` 供技术人员参考。
