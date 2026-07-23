# 气象预警功能文档

## 文档信息

| 项目 | 内容 |
|------|------|
| 版本 | v3.0 |
| 编写日期 | 2026-07-21 |
| 创建人  | 舒新胜            |
| 适用对象 | 业务人员、开发人员、运维人员 |
| 文档用途 | RAG知识库检索 |

---

## 一、功能概述

### 1.1 什么是气象预警

气象预警功能是一套面向公路交通管理的气象灾害预警系统，用于接收、处理和响应各类气象灾害预警信息（如暴雨、暴雪、大雾、路面结冰等），确保公路交通安全畅通。系统分为**总中心**和**路段**两个维度进行预警管理。

### 1.2 核心业务场景

| 场景 | 描述 | 涉及角色 |
|------|------|----------|
| 预警上报 | 总中心或路段接收气象部门发布的预警信息并录入系统 | 总中心/路段 |
| 预警转发 | 将预警信息转发到受影响的路段单位 | 总中心 |
| 预警响应 | 路段单位对预警信息进行响应确认 | 路段 |
| 预警处置 | 根据预警级别采取相应的处置措施（巡查、交通管控、物资调度等） | 总中心/路段 |
| 预警结束 | 预警解除后进行结案处理 | 总中心/路段 |
| 预警撤销 | 撤销已发布的预警 | 路段 |
| 预警忽略 | 对不涉及本路段的预警进行忽略处理 | 路段 |
| 设置巡查队 | 为预警设置负责巡查的队伍 | 路段 |
| 关联事件 | 将预警与具体的突发事件进行关联 | 路段 |
| 统计分析 | 驾驶舱统计、数量查询、数据导出 | 总中心/路段 |
| 巡查数据同步 | 定时从巡查系统同步巡查数据到预警记录 | 系统自动 |
| 预警结束通知 | 预警结束时间到达时自动通知相关人员 | 系统自动 |

### 1.3 系统角色

| 角色 | 职责 | 数据范围 |
|------|------|----------|
| 总中心 | 接收预警、转发预警、监控全局预警状态、统计分析 | 所有路段的预警数据 |
| 路段单位 | 接收预警、响应预警、执行处置措施、上报处置情况 | 本单位管辖范围内的预警数据 |

### 1.4 预警级别说明

| 级别 | 颜色 | 含义 | 处理要求 |
|------|------|------|----------|
| RED | 红色 | 最高级别，需立即响应 | 立即启动应急响应，调度所有资源 |
| ORANGE | 橙色 | 高级别，需快速响应 | 30分钟内完成响应，启动应急预案 |
| YELLOW | 黄色 | 中级别，需关注响应 | 1小时内完成响应，加强巡查 |
| BLUE | 蓝色 | 低级别，常规响应 | 正常响应，关注天气变化 |
| NONE | - | 无等级 | 常规记录，无需特别处理 |

---

## 二、业务流程

### 2.1 预警生命周期

```
预警发布 → 预警上报 → 预警转发 → 预警响应 → 预警处置 → 预警结束
    ↓           ↓           ↓           ↓           ↓           ↓
 气象部门   总中心/路段   总中心→路段    路段确认    执行措施    结案归档
```

### 2.2 总中心预警流程

```mermaid
flowchart TD
    A[气象部门发布预警] --> B[总中心接收预警信息]
    B --> C{是否需要转发?}
    C -->|是| D[选择受影响路段]
    D --> E[创建总中心预警记录 WEATHER_WARNING]
    E --> F[创建路段预警记录 WEATHER_WARNING_ROAD]
    F --> G[推送Kafka消息]
    G --> H[推送WebSocket通知]
    H --> I[通知路段单位]
    I --> J[路段单位响应]
    J --> K[路段单位处置]
    K --> L{所有路段完成?}
    L -->|否| K
    L -->|是| M[总中心结案]
    M --> N[标记预警为已完结]
    C -->|否| O[总中心自行处置]
    O --> P[结案]
```

### 2.3 路段预警流程

```mermaid
flowchart TD
    A[接收总中心转发的预警] --> B{5分钟内响应?}
    B -->|是| C[确认响应 RESPONDED]
    B -->|否| D[标记响应超时]
    C --> E{是否需要忽略?}
    E -->|是| F[忽略预警 IGNORED]
    E -->|否| G[设置巡查队]
    G --> H[安排巡查任务]
    H --> I[执行处置措施]
    I --> J[记录处置情况]
    J --> K[结束预警 COMPLETED]
    F --> L[记录忽略原因]
```

### 2.4 状态流转图

```
DISPATCHED(派单)
    │
    ├── 响应 ──→ RESPONDED(响应)
    │               │
    │               ├── 处置 ──→ DISPOSAL(处置)
    │               │               │
    │               │               └── 结束 ──→ COMPLETED(结束)
    │               │
    │               └── 结束 ──→ COMPLETED(结束)
    │
    └── 忽略 ──→ IGNORED(无需响应)
```

### 2.5 定时任务流程

```mermaid
flowchart TD
    A[WeatherWarningTask<br/>每5分钟执行] --> B[查询待同步巡查数据的预警]
    B --> C[调用巡查系统API获取数据]
    C --> D[统计巡查次数/人数/车辆/里程]
    D --> E[更新路段预警记录]
    
    F[WeatherWarningEndTask<br/>每2分钟执行] --> G[查询预警结束时间已到且未通知的预警]
    G --> H[推送WebSocket结束通知]
    H --> I[标记已通知]
```

---

## 三、数据库表结构

### 3.1 表关系图

```mermaid
erDiagram
    WEATHER_WARNING ||--o{ WEATHER_WARNING_ROAD : "1:N"
    WEATHER_WARNING ||--o{ WEATHER_WARNING_CHANGE_LOG : "1:N"
    WEATHER_WARNING_ROAD ||--o{ WEATHER_TRAFFIC_CONTROL_INFO : "1:N"
    WEATHER_WARNING_ROAD }o--|| ROAD_AREA : "N:1"
    WEATHER_WARNING_ROAD }o--|| PATROL_MONITOR_STATION : "N:1"
    ROAD_AREA }o--|| PATROL_MONITOR_STATION : "N:1"
    WEATHER_WARNING_ROAD }o--|| EVENTINFO : "N:1"
    CALL_RECORD_WEATHER_WARNING }o--|| WEATHER_WARNING_ROAD : "N:1"
```

### 3.2 WEATHER_WARNING（总中心预警表）

| 字段名 | 类型 | 说明 | 关联 |
|--------|------|------|------|
| ID | VARCHAR | 主键 | |
| EXT_ID | VARCHAR | 外部系统ID | |
| FORECAST_SOURCE | VARCHAR | 预警来源（枚举） | ForecastSourceEnum |
| FORECAST_TYPE | VARCHAR | 预警类型（枚举，支持多值逗号分隔） | ForecastTypeEnum |
| FORECAST_LEVEL | VARCHAR | 预警级别（枚举，支持多值逗号分隔） | ForecastLevelEnum |
| WARNING_TITLE | VARCHAR | 预警标题 | |
| WARNING_PUBLISH_TIME | TIMESTAMP | 预警发布时间 | |
| WARNING_START_TIME | TIMESTAMP | 预警开始时间 | |
| WARNING_END_TIME | TIMESTAMP | 预警结束时间 | |
| FORWARD_TIME | TIMESTAMP | 转发时间 | |
| FORWARD_ORG | VARCHAR | 转发单位 | |
| FORWARD_LEVEL | VARCHAR | 转发级别（ROAD/CENTER） | |
| FORWARD_LEVEL_EDITABLE | VARCHAR | 转发级别(可修改) | ForwardLevelEditableEnum |
| RESPONSE_TIME | TIMESTAMP | 响应时间 | |
| HANDLE_TIME | TIMESTAMP | 处置时间 | |
| DISPOSAL_STAGE | VARCHAR | 处置阶段 | DisposalStageEnum |
| ROAD_ID | VARCHAR | 影响路段ID（多值逗号分隔） | ROAD_AREA.ROAD_ID |
| ROAD_NAME | VARCHAR | 影响路段名称 | |
| WARNING_DESCRIPTION | VARCHAR | 预警描述 | |
| RESPONSE_LEVEL | VARCHAR | 响应级别 | ResponseLevelEnum |
| ADMIN_LEVEL | VARCHAR | 行政等级 | AdminLevelEnum |
| ATTACHMENT_ID | VARCHAR | 附件ID | |
| UPLOAD_USER_ID | VARCHAR | 上报人ID | |
| UPLOAD_USER_NAME | VARCHAR | 上报人名称 | |
| UPLOAD_USER_ORG_ID | VARCHAR | 上报机构ID | |
| UPLOAD_USER_ORG | VARCHAR | 上报机构名称 | |
| UPDATE_TIME | TIMESTAMP | 更新时间 | |
| TERMINATE_TIME | TIMESTAMP | 结束时间 | |
| END_NOTIFY | VARCHAR | 结束通知标记 | |
| ADCODE | VARCHAR | 行政区划代码（多值逗号分隔） | |
| DISTRICT_NAME | VARCHAR | 行政区划名称（多值逗号分隔） | |
| SYNC_XUNCHA | INTEGER | 是否同步巡查（0-未同步，1-已同步） | |
| PATROL_TEAM_ID | VARCHAR | 巡查队ID（多值逗号分隔） | |
| PATROL_TEAM_NAME | VARCHAR | 巡查队名称 | |
| MANAGE_UNIT | VARCHAR | 管理单位 | |
| CONTACT_PERSON | VARCHAR | 联系人 | |
| CONTACT_PHONE | VARCHAR | 联系电话 | |
| SOIL_WATER_RATE | VARCHAR | 土壤含水率 | |
| EVENT_ID | VARCHAR | 关联事件ID | EVENTINFO.ID |
| DISPATCH_ROAD_NAMES | VARCHAR | 调度路段名称 | |
| PRESET_POINT | VARCHAR | 预置点位 | |
| ALLOCATED_TO | VARCHAR | 分配对象 | |
| DISPATCH_TEAM_COUNT | INTEGER | 调度队伍数量 | |
| CALL_OUT_MECHANISM_FLAG | VARCHAR | 叫应机制标志 | |
| IMPACT_SCOPE | DOUBLE | 影响范围 | |
| WARNING_ROAD_SECTION | VARCHAR | 预警路段 | |
| WARNING_MILEAGE | VARCHAR | 预警里程 | |
| IS_RESPONSE_REQUIRED | VARCHAR | 是否需要响应（Y/N） | |
| IS_MEETING_REQUIRED | VARCHAR | 是否需要会议（Y/N） | |
| MEETING_ORG | VARCHAR | 会议组织 | |
| MEETING_LEADER | VARCHAR | 会议领导 | |
| MEETING_POST | VARCHAR | 会议职务 | |
| COORDINATION_LEVEL | VARCHAR | 协调级别 | |
| IS_DISPATCH_REQUIRED | VARCHAR | 是否需要调度（Y/N） | |
| DISPATCH_LEVEL | VARCHAR | 调度级别 | |
| OTHER_INSPECTION_CONTENT | VARCHAR | 其他巡查内容 | |
| IS_DISPOSAL_REQUIRED | VARCHAR | 是否需要处置（Y/N） | |
| NEW_MEDIA | VARCHAR | 新媒体发布渠道（枚举，多值逗号分隔） | NewMediaEnum |
| TRADITIONAL_MEDIA | VARCHAR | 传统媒体发布渠道（枚举，多值逗号分隔） | TraditionalMediaEnum |
| MAP_SOFTWARE | VARCHAR | 地图软件发布渠道（枚举，多值逗号分隔） | MapSoftwareEnum |
| INDUSTRY_WINDOW | VARCHAR | 行业窗口发布渠道（枚举，多值逗号分隔） | IndustryWindowEnum |
| VIDEO_INSPECTION | VARCHAR | 视频巡查方式（枚举，多值逗号分隔） | VideoInspectionEnum |
| OTHER_INSPECTION | VARCHAR | 其他巡查方式（枚举，多值逗号分隔） | OtherInspectionEnum |
| OTHER_INSPECTION_DESC | VARCHAR | 其他巡查方式描述 | |
| ROAD_DISASTER_FLAG | VARCHAR | 道路灾害标志（Y/N） | |
| ROAD_DISASTER_DESC | VARCHAR | 道路灾害描述 | |
| DISPATCH_PERSONNEL_FLAG | VARCHAR | 调度人员标志（Y/N） | |
| DISPATCH_EQUIPMENT_FLAG | VARCHAR | 调度设备标志（Y/N） | |
| DISPATCH_MATERIAL_FLAG | VARCHAR | 调度物资标志（Y/N） | |
| OTHER_MEASURES_DESC | VARCHAR | 其他措施描述 | |
| INFO_RELEASE_TARGETS | VARCHAR | 信息发布对象 | |
| ROAD_INSPECTION_TYPES | VARCHAR | 道路巡查类型 | |
| DISPOSAL_MEASURE | VARCHAR | 处置措施 | |
| DISPOSAL_MEASURE_COPY | VARCHAR | 处置措施副本 | |
| PATROL_PERSON_COUNT | INTEGER | 巡查人数 | |
| PATROL_VEHICLE_COUNT | INTEGER | 巡查车辆数 | |
| PROBLEM_FOUND_COUNT | INTEGER | 发现问题数 | |
| PATROL_MILEAGE_KM | DOUBLE | 巡查里程（公里） | |
| PATROL_TIMES | INTEGER | 巡查次数 | |
| IS_TRAFFIC_CONTROL | VARCHAR | 是否交通管控（Y/N） | |
| IS_ESCALATED_CONTROL | VARCHAR | 是否提级管控（Y/N） | |
| ESCALATED_TIMES | INTEGER | 提级次数 | |
| CLOSED_TOLLS | VARCHAR | 封闭收费站 | |
| NIGHT_CLOSED_ROADS | VARCHAR | 夜间封闭道路 | |
| MAINLINE_CLOSED_ROADS | VARCHAR | 主线封闭道路 | |
| TIME_CLOSED_ROADS | VARCHAR | 临时封闭道路 | |
| FLOW_CONTROL_ROADS | VARCHAR | 流量控制道路 | |
| SPEED_LIMIT_ROADS | VARCHAR | 限速道路 | |
| VEHICLE_LIMIT_ROADS | VARCHAR | 限行道路 | |
| PROMPT_ROADS | VARCHAR | 提示道路 | |
| IS_WARNING_BLOCK | VARCHAR | 是否预警阻断（Y/N） | |
| WARNING_BLOCK_REMARK | VARCHAR | 预警阻断备注 | |
| IS_KEYPOINT_GUARD | VARCHAR | 是否重点守护（Y/N） | |
| KEYPOINT_GUARD_REMARK | VARCHAR | 重点守护备注 | |
| DISPATCH_PERSON_COUNT | INTEGER | 调度人数 | |
| DISPATCH_EXCAVATOR | INTEGER | 调度挖掘机数 | |
| DISPATCH_LOADER | INTEGER | 调度装载机数 | |
| DISPATCH_BULLDOZER | INTEGER | 调度推土机数 | |
| DISPATCH_PUMP_TRUCK | INTEGER | 调度泵车数 | |
| DISPATCH_TRANSPORTER | INTEGER | 调度运输车数 | |
| DISPATCH_CRANE | INTEGER | 调度吊车数 | |
| DISPATCH_LIGHT_VEHICLE | INTEGER | 调度轻型车辆数 | |
| DISPATCH_OTHER_MACHINE | INTEGER | 调度其他机械数 | |
| DISPATCH_SAND | DOUBLE | 调度砂石量 | |
| DISPATCH_CEMENT | DOUBLE | 调度水泥量 | |
| DISPATCH_SACK | INTEGER | 调度编织袋数 | |
| DISPATCH_WATERPROOF_CLOTH | DOUBLE | 调度防水布量 | |
| DISPATCH_STEEL_PLATE | DOUBLE | 调度钢板量 | |
| DISPATCH_OTHER_MATERIAL | VARCHAR | 调度其他物资 | |
| PRESET_POSITIONS | INTEGER | 预置点位数量 | |
| PRESET_TEAM_COUNT | INTEGER | 预置队伍数量 | |
| PRESET_PERSON_COUNT | INTEGER | 预置人员数量 | |
| PRESET_EXCAVATOR | INTEGER | 预置挖掘机数 | |
| PRESET_LOADER | INTEGER | 预置装载机数 | |
| PRESET_BULLDOZER | INTEGER | 预置推土机数 | |
| PRESET_PUMP_TRUCK | INTEGER | 预置泵车数 | |
| PRESET_TRANSPORTER | INTEGER | 预置运输车数 | |
| PRESET_CRANE | INTEGER | 预置吊车数 | |
| PRESET_LIGHT_VEHICLE | INTEGER | 预置轻型车辆数 | |
| PRESET_OTHER_MACHINE | INTEGER | 预置其他机械数 | |
| PRESET_SAND | DOUBLE | 预置砂石量 | |
| PRESET_CEMENT | DOUBLE | 预置水泥量 | |
| PRESET_SACK | INTEGER | 预置编织袋数 | |
| PRESET_WATERPROOF_CLOTH | DOUBLE | 预置防水布量 | |
| PRESET_STEEL_PLATE | DOUBLE | 预置钢板量 | |
| PRESET_OTHER_MATERIAL | VARCHAR | 预置其他物资 | |

### 3.3 WEATHER_WARNING_ROAD（路段预警表）

| 字段名 | 类型 | 说明 | 关联 |
|--------|------|------|------|
| ID | VARCHAR | 主键 | |
| WARNING_ID | VARCHAR | 关联总中心预警ID | WEATHER_WARNING.ID |
| ROAD_ID | VARCHAR | 路段ID | ROAD_AREA.ROAD_ID |
| ROAD_NAME | VARCHAR | 路段名称 | |
| FORECAST_SOURCE | VARCHAR | 预警来源（枚举） | ForecastSourceEnum |
| FORECAST_TYPE | VARCHAR | 预警类型（枚举，支持多值逗号分隔） | ForecastTypeEnum |
| FORECAST_LEVEL | VARCHAR | 预警级别（枚举，支持多值逗号分隔） | ForecastLevelEnum |
| FORECAST_STATUS | VARCHAR | 预警状态 | ForecastStatusEnum |
| WARNING_TITLE | VARCHAR | 预警标题 | |
| WARNING_PUBLISH_TIME | TIMESTAMP | 预警发布时间 | |
| FORWARD_TIME | TIMESTAMP | 转发时间 | |
| FORWARD_ORG | VARCHAR | 转发单位 | |
| FORWARD_LEVEL | VARCHAR | 转发级别 | |
| FORWARD_LEVEL_EDITABLE | VARCHAR | 转发级别(可修改) | |
| RESPONSE_TIME | TIMESTAMP | 响应时间 | |
| HANDLE_TIME | TIMESTAMP | 处置时间 | |
| TERMINATE_TIME | TIMESTAMP | 结束时间 | |
| REVOKE_TIME | TIMESTAMP | 撤销时间 | |
| IGNORE_TIME | TIMESTAMP | 忽略时间 | |
| DISPOSAL_STAGE | VARCHAR | 处置阶段 | DisposalStageEnum |
| RESPONSE_LEVEL | VARCHAR | 响应级别 | ResponseLevelEnum |
| EVENT_ID | VARCHAR | 关联事件ID | EVENTINFO.ID |
| PATROL_ID | VARCHAR | 巡查队ID（多个用逗号分隔） | |
| PATROL_NAME | VARCHAR | 巡查队名称（JSON格式） | |
| PATROL_TEAM_ID | VARCHAR | 巡查队ID | |
| PATROL_TEAM_NAME | VARCHAR | 巡查队名称 | |
| PATROL_PERSON_COUNT | INTEGER | 巡查人数 | |
| PATROL_VEHICLE_COUNT | INTEGER | 巡查车辆数 | |
| PROBLEM_FOUND_COUNT | INTEGER | 发现问题数 | |
| PATROL_MILEAGE_KM | DOUBLE | 巡查里程（公里） | |
| PATROL_TIMES | INTEGER | 巡查次数 | |
| VIDEO_PATROL_COUNT | INTEGER | 视频巡查次数 | |
| UAV_PATROL_COUNT | INTEGER | 无人机巡查次数 | |
| OTHER_PATROL_COUNT | INTEGER | 其他巡查次数 | |
| IS_TRAFFIC_CONTROL | VARCHAR | 是否交通管控（Y/N） | |
| IS_ESCALATED_CONTROL | VARCHAR | 是否提级管控（Y/N） | |
| ESCALATED_TIMES | INTEGER | 提级次数 | |
| CLOSED_TOLLS | INTEGER | 封闭收费站数量 | |
| NIGHT_CLOSED_ROADS | INTEGER | 夜间封闭道路数量 | |
| MAINLINE_CLOSED_ROADS | INTEGER | 主线封闭道路数量 | |
| TIME_CLOSED_ROADS | INTEGER | 临时封闭道路数量 | |
| FLOW_CONTROL_ROADS | INTEGER | 流量控制道路数量 | |
| SPEED_LIMIT_ROADS | INTEGER | 限速道路数量 | |
| VEHICLE_LIMIT_ROADS | INTEGER | 限行道路数量 | |
| PROMPT_ROADS | VARCHAR | 提示道路 | |
| IS_WARNING_BLOCK | VARCHAR | 是否预警阻断（Y/N） | |
| WARNING_BLOCK_REMARK | VARCHAR | 预警阻断备注 | |
| IS_KEYPOINT_GUARD | VARCHAR | 是否重点守护（Y/N） | |
| KEYPOINT_GUARD_REMARK | VARCHAR | 重点守护备注 | |
| DISPATCH_PERSON_COUNT | INTEGER | 调度人数 | |
| DISPATCH_EXCAVATOR | INTEGER | 调度挖掘机数 | |
| DISPATCH_LOADER | INTEGER | 调度装载机数 | |
| DISPATCH_BULLDOZER | INTEGER | 调度推土机数 | |
| DISPATCH_PUMP_TRUCK | INTEGER | 调度泵车数 | |
| DISPATCH_TRANSPORTER | INTEGER | 调度运输车数 | |
| DISPATCH_CRANE | INTEGER | 调度吊车数 | |
| DISPATCH_LIGHT_VEHICLE | INTEGER | 调度轻型车辆数 | |
| DISPATCH_OTHER_MACHINE | INTEGER | 调度其他机械数 | |
| DISPATCH_SAND | DOUBLE | 调度砂石量 | |
| DISPATCH_CEMENT | DOUBLE | 调度水泥量 | |
| DISPATCH_SACK | INTEGER | 调度编织袋数 | |
| DISPATCH_WATERPROOF_CLOTH | DOUBLE | 调度防水布量 | |
| DISPATCH_STEEL_PLATE | DOUBLE | 调度钢板量 | |
| DISPATCH_OTHER_MATERIAL | VARCHAR | 调度其他物资 | |
| PRESET_POSITIONS | INTEGER | 预置点位数量 | |
| PRESET_TEAM_COUNT | INTEGER | 预置队伍数量 | |
| PRESET_PERSON_COUNT | INTEGER | 预置人员数量 | |
| PRESET_EXCAVATOR | INTEGER | 预置挖掘机数 | |
| PRESET_LOADER | INTEGER | 预置装载机数 | |
| PRESET_BULLDOZER | INTEGER | 预置推土机数 | |
| PRESET_PUMP_TRUCK | INTEGER | 预置泵车数 | |
| PRESET_TRANSPORTER | INTEGER | 预置运输车数 | |
| PRESET_CRANE | INTEGER | 预置吊车数 | |
| PRESET_LIGHT_VEHICLE | INTEGER | 预置轻型车辆数 | |
| PRESET_OTHER_MACHINE | INTEGER | 预置其他机械数 | |
| PRESET_SAND | DOUBLE | 预置砂石量 | |
| PRESET_CEMENT | DOUBLE | 预置水泥量 | |
| PRESET_SACK | INTEGER | 预置编织袋数 | |
| PRESET_WATERPROOF_CLOTH | DOUBLE | 预置防水布量 | |
| PRESET_STEEL_PLATE | DOUBLE | 预置钢板量 | |
| PRESET_OTHER_MATERIAL | VARCHAR | 预置其他物资 | |
| DISPATCH_PERSON | VARCHAR | 调度人员 | |
| DISPATCH_ROAD_NAMES | VARCHAR | 调度路段名称 | |
| DISPATCH_TEAM_COUNT | INTEGER | 调度队伍数量 | |
| STANDBY_REPORT | VARCHAR | 值班报告（JSON格式） | |
| OPERATION_REPORT | VARCHAR | 操作报告（JSON格式） | |
| IS_CONSULT_WITH_TRAFFIC_POLICE | VARCHAR | 是否与公安交警会商（Y/N） | |
| IS_TRAFFIC_CONTROL_ENABLED | VARCHAR | 是否开展交通管控（Y/N） | |
| IS_TRAFFIC_CONTROL_UPGRADED | VARCHAR | 是否提级管控（Y/N） | |
| INDUSTRY_WINDOW_COUNT | INTEGER | 行业窗口数量 | |
| MAP_SOFTWARE_COUNT | INTEGER | 地图软件数量 | |
| TRADITIONAL_MEDIA_COUNT | INTEGER | 传统媒体数量 | |
| NEW_MEDIA_COUNT | INTEGER | 新媒体数量 | |
| ADCODE | VARCHAR | 行政区划代码 | |
| DISTRICT_NAME | VARCHAR | 行政区划名称 | |
| ATTACHMENT_ID | VARCHAR | 附件ID | |
| WARNING_DESCRIPTION | VARCHAR | 预警描述 | |
| INFO_RELEASE_TARGETS | VARCHAR | 信息发布对象 | |
| ROAD_INSPECTION_TYPES | VARCHAR | 道路巡查类型 | |
| DISPOSAL_MEASURE | VARCHAR | 处置措施 | |
| DISPOSAL_MEASURE_COPY | VARCHAR | 处置措施副本 | |
| UPLOAD_USER_ID | VARCHAR | 上报人ID | |
| UPLOAD_USER_NAME | VARCHAR | 上报人名称 | |
| UPLOAD_USER_ORG_ID | VARCHAR | 上报机构ID | |
| UPLOAD_USER_ORG | VARCHAR | 上报机构名称 | |
| UPDATE_TIME | TIMESTAMP | 更新时间 | |
| IGNORE_REMARK | VARCHAR | 忽略备注 | |
| CALL_OUT_MECHANISM_FLAG | VARCHAR | 叫应机制标志 | |
| IMPACT_SCOPE | DOUBLE | 影响范围 | |
| WARNING_ROAD_SECTION | VARCHAR | 预警路段 | |
| WARNING_MILEAGE | VARCHAR | 预警里程 | |
| IS_RESPONSE_REQUIRED | VARCHAR | 是否需要响应（Y/N） | |
| IS_MEETING_REQUIRED | VARCHAR | 是否需要会议（Y/N） | |
| MEETING_ORG | VARCHAR | 会议组织 | |
| MEETING_LEADER | VARCHAR | 会议领导 | |
| MEETING_POST | VARCHAR | 会议职务 | |
| COORDINATION_LEVEL | VARCHAR | 协调级别 | |
| IS_DISPATCH_REQUIRED | VARCHAR | 是否需要调度（Y/N） | |
| DISPATCH_LEVEL | VARCHAR | 调度级别 | |
| OTHER_INSPECTION_CONTENT | VARCHAR | 其他巡查内容 | |
| IS_DISPOSAL_REQUIRED | VARCHAR | 是否需要处置（Y/N） | |
| NEW_MEDIA | VARCHAR | 新媒体发布渠道 | |
| TRADITIONAL_MEDIA | VARCHAR | 传统媒体发布渠道 | |
| MAP_SOFTWARE | VARCHAR | 地图软件发布渠道 | |
| INDUSTRY_WINDOW | VARCHAR | 行业窗口发布渠道 | |
| VIDEO_INSPECTION | VARCHAR | 视频巡查方式 | |
| OTHER_INSPECTION | VARCHAR | 其他巡查方式 | |
| OTHER_INSPECTION_DESC | VARCHAR | 其他巡查方式描述 | |
| ROAD_DISASTER_FLAG | VARCHAR | 道路灾害标志（Y/N） | |
| ROAD_DISASTER_DESC | VARCHAR | 道路灾害描述 | |
| DISPATCH_PERSONNEL_FLAG | VARCHAR | 调度人员标志（Y/N） | |
| DISPATCH_EQUIPMENT_FLAG | VARCHAR | 调度设备标志（Y/N） | |
| DISPATCH_MATERIAL_FLAG | VARCHAR | 调度物资标志（Y/N） | |
| OTHER_MEASURES_DESC | VARCHAR | 其他措施描述 | |
| MANAGE_UNIT | VARCHAR | 管理单位 | |
| CONTACT_PERSON | VARCHAR | 联系人 | |
| CONTACT_PHONE | VARCHAR | 联系电话 | |
| SOIL_WATER_RATE | VARCHAR | 土壤含水率 | |
| PRESET_POINT | VARCHAR | 预置点位 | |
| ALLOCATED_TO | VARCHAR | 分配对象 | |
| ADMIN_LEVEL | VARCHAR | 行政等级 | AdminLevelEnum |
| TOTAL_COUNT | INTEGER | 统计-总数 | |
| RESPONSE_COUNT | INTEGER | 统计-已响应数 | |
| TIMEOUT_COUNT | INTEGER | 统计-超时数 | |
| REPLY_COUNT | INTEGER | 统计-已回复数 | |
| COMPLETED_COUNT | INTEGER | 统计-已完成数 | |
| RESPONSE_TIMEOUT | VARCHAR | 是否超时（Y/N） | |

### 3.4 WEATHER_WARNING_CHANGE_LOG（修改日志表）

| 字段名 | 类型 | 说明 |
|--------|------|------|
| ID | VARCHAR | 主键 |
| WARNING_ID | VARCHAR | 总中心预警ID（路段预警时为空） |
| WARNING_ROAD_ID | VARCHAR | 路段预警ID（总中心预警时为空） |
| OPT_TYPE | VARCHAR | 操作类型（MODIFY） |
| OPT_USER_ID | VARCHAR | 操作人ID |
| OPT_USER_NAME | VARCHAR | 操作人名称 |
| OPT_ORG_ID | VARCHAR | 操作机构ID |
| OPT_ORG_NAME | VARCHAR | 操作机构名称 |
| OPT_TIME | TIMESTAMP | 操作时间 |
| BEFORE_CONTENT | VARCHAR | 修改前内容（JSON格式） |
| AFTER_CONTENT | VARCHAR | 修改后内容（JSON格式） |
| CHANGE_FIELDS | VARCHAR | 修改字段列表（逗号分隔） |
| CHANGE_CONTENT | VARCHAR | 修改内容描述（人性化格式） |
| REMARK | VARCHAR | 备注 |

### 3.5 WEATHER_TRAFFIC_CONTROL_INFO（管控信息表）

| 字段名 | 类型 | 说明 | 关联 |
|--------|------|------|------|
| ID | VARCHAR | 主键 | |
| WEATHER_WARNING_ROAD_ID | VARCHAR | 关联路段预警ID | WEATHER_WARNING_ROAD.ID |
| EVENT_ID | VARCHAR | 关联事件ID | EVENTINFO.ID |
| PARENT_ID | VARCHAR | 父级ID | |
| ROAD_NAME | VARCHAR | 路段名称 | |
| LOCATION_TYPE | INTEGER | 位置类型 | |
| START_STAKE_NUMBER | VARCHAR | 起点桩号 | |
| END_STAKE_NUMBER | VARCHAR | 终点桩号 | |
| DIRECTION | VARCHAR | 方向 | |
| LOCALE | VARCHAR | 位置描述 | |
| CONTROL_MEASURES | VARCHAR | 管控措施 | |
| START_TIME | DATE | 开始时间 | |
| EXPECTED_END_TIME | DATE | 预计结束时间 | |
| END_TIME | DATE | 结束时间 | |
| CONTROL_STATUS | VARCHAR | 管控状态 | |
| REMARK | VARCHAR | 备注 | |
| IS_CONSULT_WITH_TRAFFIC_POLICE | VARCHAR | 是否与公安交警会商（Y/N） | |
| IS_TRAFFIC_CONTROL_ENABLED | VARCHAR | 是否开展交通管控（Y/N） | |
| IS_TRAFFIC_CONTROL_UPGRADED | VARCHAR | 是否提级管控（Y/N） | |
| NEW_MEDIA_COUNT | INTEGER | 新媒体数量 | |
| TRADITIONAL_MEDIA_COUNT | INTEGER | 传统媒体数量 | |
| MAP_SOFTWARE_COUNT | INTEGER | 地图软件数量 | |
| INDUSTRY_WINDOW_COUNT | INTEGER | 行业窗口数量 | |
| UPDATE_TIME | TIMESTAMP | 更新时间 | |
| CREATE_TIME | TIMESTAMP | 创建时间 | |

### 3.6 ROAD_AREA（路段区域表）

| 字段名 | 类型 | 说明 | 关联 |
|--------|------|------|------|
| ID | VARCHAR | 主键 | |
| ROAD_ID | VARCHAR | 路段ID | |
| ROAD_NAME | VARCHAR | 路段名称 | |
| ROAD_SHORT_NAME | VARCHAR | 路段简称 | |
| START_END_PILE | VARCHAR | 起止桩号 | |
| ADMINISTRATIVE_REGION | VARCHAR | 行政区划名称 | |
| ADCODE | VARCHAR | 行政区划代码 | |
| MANAGED_LENGTH_KM | DECIMAL | 管理长度（公里） | |
| EXTENDED_LENGTH_KM | DECIMAL | 外延长度（公里） | |
| TOLL_STATION_COUNT | INTEGER | 收费站数量 | |
| SERVICE_AREA_COUNT | INTEGER | 服务区数量 | |
| VIDEO_SERVICE_COUNT | INTEGER | 视频服务区数量 | |
| TUNNEL_COUNT | INTEGER | 隧道数量 | |
| VIDEO_TUNNEL_COUNT | INTEGER | 视频隧道数量 | |
| BRIDGE_COUNT | INTEGER | 桥梁数量 | |
| VIDEO_BRIDGE_COUNT | INTEGER | 视频桥梁数量 | |
| OPEN_DATE | DATE | 开通日期 | |
| REMARK | VARCHAR | 备注 | |
| CREATE_TIME | DATE | 创建时间 | |
| UPDATE_TIME | DATE | 更新时间 | |
| MONITOR_STATION | VARCHAR | 监控站名称 | |

### 3.7 PATROL_MONITOR_STATION（巡查监控站表）

| 字段名 | 类型 | 说明 | 关联 |
|--------|------|------|------|
| ID | VARCHAR | 主键 | |
| ROAD_NAME | VARCHAR | 路段名称 | |
| REMARK | VARCHAR | 备注 | |
| MONITOR_STATION | VARCHAR | 监控站名称 | |
| ROAD_ID | VARCHAR | 路段ID | ROAD_AREA.ROAD_ID |
| PATROL_TEAM_NAME | VARCHAR | 巡查队名称 | |
| PATROL_TEAM_ID | VARCHAR | 巡查队ID | |
| TYPE | VARCHAR | 类型（0-监控站，1-区域） | |
| ADCODE | VARCHAR | 行政区划代码 | |

### 3.8 CALL_RECORD_WEATHER_WARNING（叫应记录表）

| 字段名 | 类型 | 说明 | 关联 |
|--------|------|------|------|
| ID | VARCHAR | 主键 | |
| JOB_ID | VARCHAR | 任务ID | |
| WEATHER_WARNING_ROAD_ID | VARCHAR | 关联路段预警ID | WEATHER_WARNING_ROAD.ID |
| TYPE | VARCHAR | 类型 | |

---

## 四、接口列表

### 4.1 总中心预警接口（WeatherWarningController）

| 接口路径 | 方法 | 说明 |
|----------|------|------|
| /weather-warning/report | POST | 气象预警上报(总中心) |
| /weather-warning/extReport | POST | 气象预警上报(总中心扩展) |
| /weather-warning/handle | POST | 气象预警处置(总中心) |
| /weather-warning/detail | GET | 气象预警详情(总中心) |
| /weather-warning/modify | POST | 气象预警修改(总中心) |
| /weather-warning/changeLog | GET | 修改日志查询(总中心) |
| /weather-warning/groupByLevel | GET | 预警级别汇总(总中心) |
| /weather-warning/export | GET | 预警数据导出(总中心) |
| /weather-warning/list | GET | 预警列表(总中心，分页) |
| /weather-warning/countDashBoard | GET | 驾驶舱数量查询(总中心) |

#### 4.1.1 /weather-warning/report - 气象预警上报

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarning | 是 | 预警数据模型 |
| roadInfoList | List\<RoadArea\> | 是 | 受影响路段列表 |
| orgInfo | SysOrgInfo | 是 | 上报机构信息 |
| loginAccount | SysAccount | 是 | 上报人信息 |
| loginOrgInfo | SysOrgInfo | 是 | 登录机构信息 |
| adcodeList | List\<String\> | 否 | 行政区划代码列表 |

**业务逻辑**：
1. 校验预警结束时间（连续降雨响应类型除外）
2. 校验路段信息不能为空
3. 校验路段所属行政区是否匹配
4. 构造总中心预警数据，设置转发级别为CENTER
5. 根据路段数量创建对应的路段预警记录
6. 自动关联巡查队（通过PatrolMonitorStationService查询）
7. 推送Kafka消息到对应路段topic
8. 推送WebSocket通知到总中心用户（机构ID: 1, be2a3ac3313e45b786578373e7ffee89）
9. 保存总中心预警和路段预警记录

#### 4.1.2 /weather-warning/extReport - 气象预警上报(扩展)

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarning | 是 | 预警数据模型，需包含DistrictCode |
| orgInfo | SysOrgInfo | 是 | 上报机构信息 |
| loginAccount | SysAccount | 是 | 上报人信息 |

**业务逻辑**：
1. 判断行政区代码：
   - 区级（非500000）：设置预警来源为IRS(区级)，自动查询对应路段，调用report方法
   - 市级（500000）：设置预警来源为IRS(市级)，直接保存总中心预警记录
2. 推送WebSocket通知

#### 4.1.3 /weather-warning/handle - 气象预警处置

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarning | 是 | 预警数据模型（包含ID） |

**业务逻辑**：
1. 根据ID查找预警记录
2. 更新处置时间和处置阶段为DISPOSAL

#### 4.1.4 /weather-warning/detail - 气象预警详情

**请求参数**：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| id | String | 是 | 预警ID |

**返回值**：WeatherWarning 对象，包含以下汇总信息：
- 气象预警基本信息
- 关联的路段预警列表（按路段分组，含汇总行）
- 统计数据（总数、已响应数、超时数、已回复数、已完成数）
- 合并后的媒体发布渠道、巡查方式等信息
- 交通管控、道路灾害、调度标志等汇总标识

#### 4.1.5 /weather-warning/modify - 气象预警修改

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarning | 是 | 预警数据模型（包含ID） |
| orgInfo | SysOrgInfo | 是 | 修改机构信息 |
| loginAccount | SysAccount | 是 | 修改人信息 |
| loginOrgInfo | SysOrgInfo | 是 | 登录机构信息 |

**业务逻辑**：
1. 权限校验：总中心报的预警（FORWARD_LEVEL=CENTER）只有总中心可修改
2. 时间校验：预警结束时间前可修改
3. 状态校验：已完结不可修改
4. 记录修改前的内容到修改日志
5. 更新预警记录（仅处理非空字段）
6. 记录修改后的内容到修改日志

**可修改字段**：WARNING_TITLE, FORECAST_TYPE, FORECAST_LEVEL, FORECAST_SOURCE, WARNING_START_TIME, WARNING_END_TIME, WARNING_PUBLISH_TIME, RESPONSE_TIME, ADMIN_LEVEL, WARNING_DESCRIPTION

#### 4.1.6 /weather-warning/changeLog - 修改日志查询

**请求参数**：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| id | String | 是 | 预警ID |

**返回值**：修改日志列表，包含操作人、操作时间、修改字段、修改内容描述

#### 4.1.7 /weather-warning/groupByLevel - 预警级别汇总

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| range | String | 否 | 查询范围（day-今日） |
| forecastStatus | String | 否 | 预警状态过滤 |
| forecastType | String | 否 | 预警类型过滤（多值逗号分隔） |

**返回值**：

| 字段名 | 类型 | 说明 |
|--------|------|------|
| total | Integer | 预警总数 |
| count_Red | Integer | 红色预警数 |
| count_Orange | Integer | 橙色预警数 |
| count_Yellow | Integer | 黄色预警数 |
| count_Blue | Integer | 蓝色预警数 |
| count_None | Integer | 无等级预警数 |

#### 4.1.8 /weather-warning/export - 预警数据导出

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarning | 否 | 查询条件模型 |
| forecastSource | String | 否 | 预警来源（多值逗号分隔） |
| forecastType | String | 否 | 预警类型（多值逗号分隔） |
| forecastLevel | String | 否 | 预警级别 |
| forecastStatus | String | 否 | 预警状态 |
| forwardOrg | String | 否 | 转发单位（模糊匹配） |
| warningTitle | String | 否 | 预警标题（模糊匹配） |
| forwardLevel | String | 否 | 转发级别 |
| responseTimeout | String | 否 | 是否超时（Y/N） |
| reply | String | 否 | 是否回复（Y/N） |
| response | String | 否 | 是否响应（Y/N） |
| complete | String | 否 | 是否完成（Y/N） |
| warningPushTimeBegin | Date | 否 | 发布开始时间 |
| warningPushTimeEnd | Date | 否 | 发布结束时间 |
| warningStartTimeBegin | Date | 否 | 预警开始时间开始 |
| warningStartTimeEnd | Date | 否 | 预警开始时间结束 |
| warningEndTimeBegin | Date | 否 | 预警结束时间开始 |
| warningEndTimeEnd | Date | 否 | 预警结束时间结束 |
| forwardTimeBegin | Date | 否 | 转发开始时间 |
| forwardTimeEnd | Date | 否 | 转发结束时间 |

**返回值**：Excel文件下载（WeatherWarningExportDto格式）

#### 4.1.9 /weather-warning/list - 预警列表(分页)

**请求参数**（WeatherWarningDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| page | Integer | 是 | 页码（从1开始） |
| limit | Integer | 是 | 每页条数 |
| model | WeatherWarning | 否 | 查询条件模型 |
| forecastSource | String | 否 | 预警来源（多值逗号分隔） |
| forecastType | String | 否 | 预警类型（多值逗号分隔） |
| forecastLevel | String | 否 | 预警级别 |
| forecastStatus | String | 否 | 预警状态 |
| forwardOrg | String | 否 | 转发单位（模糊匹配） |
| warningTitle | String | 否 | 预警标题（模糊匹配） |
| forwardLevel | String | 否 | 转发级别 |
| forwardLevelEditable | String | 否 | 转发级别(可修改) |
| responseTimeout | String | 否 | 是否超时（Y/N） |
| reply | String | 否 | 是否回复（Y/N） |
| response | String | 否 | 是否响应（Y/N） |
| complete | String | 否 | 是否完成（Y/N） |
| warningPushTimeBegin | Date | 否 | 发布开始时间 |
| warningPushTimeEnd | Date | 否 | 发布结束时间 |
| warningStartTimeBegin | Date | 否 | 预警开始时间开始 |
| warningStartTimeEnd | Date | 否 | 预警开始时间结束 |
| warningEndTimeBegin | Date | 否 | 预警结束时间开始 |
| warningEndTimeEnd | Date | 否 | 预警结束时间结束 |
| forwardTimeBegin | Date | 否 | 转发开始时间 |
| forwardTimeEnd | Date | 否 | 转发结束时间 |
| updateTimeBegin | Date | 否 | 更新开始时间 |
| updateTimeEnd | Date | 否 | 更新结束时间 |
| latestUpdateTimeBegin | Date | 否 | 最新更新开始时间 |
| latestUpdateTimeEnd | Date | 否 | 最新更新结束时间 |
| oderBy | String | 否 | 排序字段 |
| dashboardAll | Boolean | 否 | 是否驾驶舱模式 |

**返回值**：分页数据

| 字段名 | 类型 | 说明 |
|--------|------|------|
| data | Page\<Record\> | 分页数据 |
| totalRow | Integer | 总记录数 |
| pageNumber | Integer | 当前页码 |
| pageSize | Integer | 每页条数 |

#### 4.1.10 /weather-warning/countDashBoard - 驾驶舱数量查询

**请求参数**：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| level | String | 否 | 预警级别 |
| warningPushTimeBegin | Date | 否 | 发布开始时间 |
| warningPushTimeEnd | Date | 否 | 发布结束时间 |

**返回值**：

| 字段名 | 类型 | 说明 |
|--------|------|------|
| total_Count | Integer | 预警总数 |
| not_ReplyCount | Integer | 未回复数量 |
| not_ResponseCount | Integer | 未响应数量 |
| not_COMPLETED_COUNT | Integer | 未完成数量 |
| COMPLETED_COUNT | Integer | 已完成数量 |

---

### 4.2 路段预警接口（WeatherWarningRoadController）

| 接口路径 | 方法 | 说明 |
|----------|------|------|
| /weather-warning-road/report | POST | 路段气象预警上报 |
| /weather-warning-road/setPatrol | POST | 设置巡查队 |
| /weather-warning-road/modify | POST | 路段预警修改 |
| /weather-warning-road/changeLog | GET | 修改日志查询 |
| /weather-warning-road/handle | POST | 预警处置 |
| /weather-warning-road/revoke | POST | 预警撤销 |
| /weather-warning-road/response | POST | 预警响应 |
| /weather-warning-road/terminate | POST | 预警结束 |
| /weather-warning-road/ignored | POST | 预警忽略 |
| /weather-warning-road/detail | GET | 预警详情 |
| /weather-warning-road/list | GET | 预警列表(分页) |
| /weather-warning-road/count | GET | 数量统计 |
| /weather-warning-road/groupByRoadLevel | GET | 路段级别统计 |
| /weather-warning-road/associateEvent | POST | 关联事件 |

#### 4.2.1 /weather-warning-road/report - 路段气象预警上报

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型 |
| roadInfoList | List\<RoadArea\> | 是 | 受影响路段列表 |
| orgInfo | SysOrgInfo | 是 | 上报机构信息 |
| loginAccount | SysAccount | 是 | 上报人信息 |
| loginOrgInfo | SysOrgInfo | 是 | 登录机构信息 |
| adcodeList | List\<String\> | 是 | 行政区划代码列表 |

**业务逻辑**：
1. 校验预警结束时间（连续降雨响应类型除外）
2. 校验路段信息不能为空
3. 校验行政区代码有效性
4. 获取当前监控站对应的巡查队（通过PatrolMonitorStationService查询TYPE=0的记录）
5. 创建总中心预警记录（FORWARD_LEVEL=ROAD）
6. 创建路段预警记录（DISPOSAL_STAGE=DISPATCHED）
7. 推送Kafka消息和WebSocket通知

#### 4.2.2 /weather-warning-road/setPatrol - 设置巡查队

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID和PatrolId） |

**业务逻辑**：
1. 校验预警ID不能为空
2. 校验巡查队ID对应的队伍是否存在（通过EventOrderUnitService查询）
3. 更新巡查队信息（PatrolId和PatrolName）
4. 更新响应时间和处置阶段为RESPONDED

#### 4.2.3 /weather-warning-road/modify - 路段预警修改

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID） |
| orgInfo | SysOrgInfo | 是 | 修改机构信息 |
| loginAccount | SysAccount | 是 | 修改人信息 |

**业务逻辑**：
1. 权限校验：路段报的预警只有上报预警的监控站可修改
2. 时间校验：预警结束时间前可修改
3. 状态校验：已完结不可修改
4. 记录修改日志

**可修改字段**：WARNING_TITLE, FORECAST_TYPE, FORECAST_LEVEL, FORECAST_SOURCE, WARNING_START_TIME, WARNING_END_TIME, WARNING_PUBLISH_TIME, RESPONSE_TIME, FORWARD_LEVEL_EDITABLE, ADMIN_LEVEL, WARNING_DESCRIPTION

#### 4.2.4 /weather-warning-road/changeLog - 修改日志查询

**请求参数**：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| id | String | 是 | 路段预警ID |

**返回值**：修改日志列表

#### 4.2.5 /weather-warning-road/handle - 预警处置

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID） |

**业务逻辑**：
1. 校验预警ID和预警记录存在
2. 状态校验：只能在RESPONDED或DISPOSAL状态下填报，COMPLETED状态不可填报
3. 更新处置时间和处置阶段为DISPOSAL

#### 4.2.6 /weather-warning-road/revoke - 预警撤销

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID） |

**业务逻辑**：
1. 校验预警ID
2. 更新撤销时间和处置阶段为COMPLETED

#### 4.2.7 /weather-warning-road/response - 预警响应

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID） |

**业务逻辑**：（当前实现为空，实际响应逻辑在setPatrol方法中）

#### 4.2.8 /weather-warning-road/terminate - 预警结束

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID） |

**业务逻辑**：
1. 校验预警ID和预警记录存在
2. 状态校验：只能在DISPOSAL状态下结束
3. 更新结束时间和处置阶段为COMPLETED

#### 4.2.9 /weather-warning-road/ignored - 预警忽略

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | WeatherWarningRoad | 是 | 路段预警数据模型（包含ID和IgnoreRemark） |

**业务逻辑**：
1. 校验预警ID和预警记录存在
2. 更新忽略时间、忽略备注、结束时间、响应时间、处置时间
3. 更新处置阶段为COMPLETED

#### 4.2.10 /weather-warning-road/detail - 预警详情

**请求参数**：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| id | String | 是 | 路段预警ID |

**返回值**：WeatherWarningRoad 对象，包含：
- 预警基本信息
- 统计数据（总数、已响应数、超时数、已回复数、已完成数）
- 管理单位、联系人、联系电话（从MONITOR_STATION_PHONE和COMPANY表关联查询）
- 关联的管控信息列表（WeatherTrafficControlInfoList）

#### 4.2.11 /weather-warning-road/list - 预警列表(分页)

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| page | Integer | 是 | 页码（从1开始） |
| limit | Integer | 是 | 每页条数 |
| model | WeatherWarningRoad | 否 | 查询条件模型 |
| forecastSource | String | 否 | 预警来源（多值逗号分隔） |
| forecastType | String | 否 | 预警类型（多值逗号分隔） |
| forecastLevel | String | 否 | 预警级别 |
| forecastStatus | String | 否 | 预警状态 |
| forwardOrg | String | 否 | 转发单位（模糊匹配） |
| warningTitle | String | 否 | 预警标题（模糊匹配） |
| forwardLevel | String | 否 | 转发级别 |
| responseTimeout | String | 否 | 是否超时（Y/N） |
| reply | String | 否 | 是否回复（Y/N） |
| response | String | 否 | 是否响应（Y/N） |
| complete | String | 否 | 是否完成（Y/N） |
| warningPushTimeBegin | Date | 否 | 发布开始时间 |
| warningPushTimeEnd | Date | 否 | 发布结束时间 |
| warningStartTimeBegin | Date | 否 | 预警开始时间开始 |
| warningStartTimeEnd | Date | 否 | 预警开始时间结束 |
| warningEndTimeBegin | Date | 否 | 预警结束时间开始 |
| warningEndTimeEnd | Date | 否 | 预警结束时间结束 |

**返回值**：分页数据

#### 4.2.12 /weather-warning-road/count - 数量统计

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| orgInfo | SysOrgInfo | 是 | 查询机构信息 |

**返回值**：

| 字段名 | 类型 | 说明 |
|--------|------|------|
| NOT_RESPONDED_COUNT | Integer | 未响应数量 |
| NOT_REPLY_COUNT | Integer | 未回复数量 |
| COMPLETED_COUNT | Integer | 已完成数量 |
| not_COMPLETED_COUNT | Integer | 未完成数量 |
| TOTAL_COUNT | Integer | 预警总数 |

#### 4.2.13 /weather-warning-road/groupByRoadLevel - 路段级别统计

**返回值**：

| 字段名 | 类型 | 说明 |
|--------|------|------|
| ROAD_ID | String | 路段ID |
| ROAD_NAME | String | 路段名称 |
| FORECAST_LEVEL | String | 预警级别 |
| count | Integer | 预警数量 |

#### 4.2.14 /weather-warning-road/associateEvent - 关联事件

**请求参数**（WeatherWarningRoadDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| eventId | String | 是 | 事件ID |
| weatherId | String | 是 | 预警ID |

**业务逻辑**：
1. 校验事件ID和预警ID不能为空
2. 校验事件存在
3. 校验事件未绑定其他预警
4. 校验预警存在
5. 校验预警未绑定其他事件
6. 更新预警记录关联事件

---

### 4.3 管控信息接口（WeatherTrafficControlInfoController）

| 接口路径 | 方法 | 说明 |
|----------|------|------|
| /weather-warning/traffic-control/delete | POST | 删除管控信息 |
| /weather-warning/traffic-control/list | GET | 管控信息列表 |
| /weather-warning/traffic-control/save | POST | 批量保存管控信息 |

#### 4.3.1 /weather-warning/traffic-control/delete - 删除管控信息

**请求参数**：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| id | Long | 是 | 管控信息ID |

**返回值**：删除结果

#### 4.3.2 /weather-warning/traffic-control/list - 管控信息列表

**请求参数**（WeatherTrafficControlInfoDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| page | Integer | 是 | 页码 |
| limit | Integer | 是 | 每页条数 |
| weatherRoadId | String | 否 | 路段预警ID |
| weatherWarningId | String | 否 | 总中心预警ID（会自动查询关联的路段预警） |

**返回值**：分页的管控信息列表

#### 4.3.3 /weather-warning/traffic-control/save - 批量保存管控信息

**请求参数**（JSON Body）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| weatherTrafficControlInfoList | List\<WeatherTrafficControlInfo\> | 是 | 管控信息列表 |

**业务逻辑**：
1. 解析JSON请求体
2. 为每条记录生成ID
3. 批量保存到数据库

---

### 4.4 路段区域接口（RoadAreaController）

| 接口路径 | 方法 | 说明 |
|----------|------|------|
| /road-area/list | GET | 根据行政区查询路段 |
| /road-area/listForRoad | GET | 按组织查询路段 |

#### 4.4.1 /road-area/list - 根据行政区查询路段

**请求参数**（RoadAreaDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| page | Integer | 是 | 页码 |
| limit | Integer | 是 | 每页条数 |
| model | RoadArea | 否 | 查询条件 |

**返回值**：分页的路段区域列表

#### 4.4.2 /road-area/listForRoad - 按组织查询路段

**请求参数**（RoadAreaDto）：

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| page | Integer | 是 | 页码 |
| limit | Integer | 是 | 每页条数 |
| model | RoadArea | 否 | 查询条件 |

**返回值**：分页的路段区域列表

---

## 五、枚举定义

### 5.1 预警来源（ForecastSourceEnum）

| 代码 | 说明 |
|------|------|
| MOT | 交通运输部 |
| MET | 市气象局 |
| DMB | 区县气象局 |
| IRS_DISTRICT | IRS(区级) |
| IRS_CITY | IRS(市级) |
| TRA | 市交委 |

### 5.2 预警类型（ForecastTypeEnum）

| 代码 | 说明 |
|------|------|
| RAINSTORM | 暴雨 |
| SEVERE_CONVECTION | 强对流 |
| OTHER | 其他 |
| GEOLOGICAL_DISASTER | 地质灾害预警 |
| MOUNTAIN_FLOOD | 山洪预警 |
| ROAD_ICING | 路面结冰预警 |
| BLIZZARD | 暴雪预警 |
| HEAVY_FOG | 大雾预警 |
| CONTINUOUS_RAIN_RESPONSE | 连续降雨响应 |

### 5.3 预警级别（ForecastLevelEnum）

| 代码 | 说明 |
|------|------|
| RED | 红色 |
| ORANGE | 橙色 |
| YELLOW | 黄色 |
| BLUE | 蓝色 |
| NONE | 无等级 |

### 5.4 预警状态（ForecastStatusEnum）

| 代码 | 说明 |
|------|------|
| NOT_RESPONDED | 未响应 |
| IN_PROGRESS | 未完结 |
| FINISHED | 已完结 |

### 5.5 处置阶段（DisposalStageEnum）

| 代码 | 说明 |
|------|------|
| DISPATCHED | 派单 |
| RESPONDED | 响应 |
| DISPOSAL | 处置 |
| COMPLETED | 结束 |
| IGNORED | 无需响应 |

### 5.6 响应级别（ResponseLevelEnum）

| 代码 | 说明 |
|------|------|
| LEVEL_1 | 一级 |
| LEVEL_2 | 二级 |
| LEVEL_3 | 三级 |

### 5.7 行政等级（AdminLevelEnum）

| 代码 | 说明 |
|------|------|
| NATIONAL | 国家级 |
| PROVINCIAL | 省市级 |
| DISTRICT | 区县级 |

### 5.8 转发级别（ForwardLevelEditableEnum）

| 代码 | 说明 |
|------|------|
| ROAD | 路段 |
| CENTER | 总中心 |

### 5.9 气象叫应驾驶舱查询状态（CallDashboardStatusEnum）

| 代码 | 说明 |
|------|------|
| ALL | 所有 |
| NOT_RESPONDED | 未响应 |
| NOT_FINISHED | 未完结 |
| FINISHED | 已完结 |

### 5.10 信息发布渠道

**新媒体（NewMediaEnum）**

| 代码 | 说明 |
|------|------|
| OFFICIAL_SITE | 官方网址 |
| WEIBO | 微博 |
| WECHAT | 微信 |
| DOUYIN | 抖音 |
| KUAISHOU | 快手 |
| XHS | 小红书 |
| OTHER | 其他 |

**传统媒体（TraditionalMediaEnum）**

| 代码 | 说明 |
|------|------|
| BROADCAST | 广播 |
| TV | 电视 |
| OTHER | 其他 |

**地图软件（MapSoftwareEnum）**

| 代码 | 说明 |
|------|------|
| GAODE | 高德 |
| BAIDU | 百度 |
| TENCENT | 腾讯 |
| OTHER | 其他 |

### 5.11 巡查方式

**视频巡查（VideoInspectionEnum）**

| 代码 | 说明 |
|------|------|
| RESIDENT_SCREEN | 驻屏巡查 |
| VIDEO_INSPECTION | 视频巡查 |
| OTHER | 其他视频巡查 |

**其他巡查（OtherInspectionEnum）**

| 代码 | 说明 |
|------|------|
| UAV | 无人机巡查 |
| OTHER | 其他巡查 |

### 5.12 行业窗口（IndustryWindowEnum）

| 代码 | 说明 |
|------|------|
| VMS | 可变情报板 |
| TOLL_GATE | 收费站 |
| SERVER_SCREEN | 服务器提示牌 |
| ALARM | 告警 |
| OTHER | 其他 |

### 5.13 是/否（YesNoEnum）

| 代码 | 说明 |
|------|------|
| YES | 是 |
| NO | 否 |

---

## 六、系统架构

### 6.1 模块结构

```
cm_server/
├── biz-web/                              # 业务Web模块
│   └── src/main/java/com/shouxun/
│       ├── weatherwarning/               # 气象预警核心模块
│       │   ├── WeatherWarningEnum.java   # 枚举定义(13个枚举)
│       │   ├── controller/               # 控制器层
│       │   │   ├── WeatherWarningController.java       # 总中心预警控制器(10个接口)
│       │   │   ├── WeatherWarningRoadController.java    # 路段预警控制器(14个接口)
│       │   │   └── WeatherTrafficControlInfoController.java # 管控信息控制器(3个接口)
│       │   ├── service/                  # 服务层接口
│       │   │   ├── WeatherWarningService.java          # 总中心预警服务接口
│       │   │   ├── WeatherWarningRoadService.java       # 路段预警服务接口
│       │   │   └── CallRecordWeatherWarningService.java # 叫应记录服务接口
│       │   ├── service/impl/             # 服务层实现
│       │   │   ├── WeatherWarningServiceImpl.java       # 总中心预警服务实现
│       │   │   ├── WeatherWarningRoadServiceImpl.java    # 路段预警服务实现
│       │   │   └── CallRecordWeatherWarningServiceImpl.java # 叫应记录服务实现
│       │   └── dto/                      # 数据传输对象
│       │       ├── WeatherWarningDto.java               # 总中心预警参数
│       │       ├── WeatherWarningRoadDto.java          # 路段预警参数
│       │       ├── WeatherTrafficControlInfoDto.java   # 管控信息参数
│       │       ├── WeatherWarningExportDto.java        # 导出数据结构
│       │       └── StatisticsData.java                  # 统计数据结构
│       ├── roadarea/                     # 路段区域模块
│       │   ├── controller/
│       │   │   └── RoadAreaController.java             # 路段区域控制器(2个接口)
│       │   ├── service/
│       │   │   ├── RoadAreaService.java                # 路段区域服务接口
│       │   │   └── impl/RoadAreaServiceImpl.java       # 路段区域服务实现
│       │   └── dto/
│       │       └── RoadAreaDto.java                    # 路段区域参数
│       └── common/task/                  # 定时任务模块
│           ├── WeatherWarningTask.java                 # 巡查数据同步任务(每5分钟)
│           └── WeatherWarningEndTask.java              # 预警结束通知任务(每2分钟)
│
├── base-generation/                      # 基础代码生成模块
│   └── src/main/java/com/shouxun/oracle/
│       ├── model/                        # 数据模型
│       │   ├── WeatherWarning.java                     # 总中心预警模型
│       │   ├── base/BaseWeatherWarning.java            # 总中心预警基类
│       │   ├── WeatherWarningRoad.java                 # 路段预警模型
│       │   ├── base/BaseWeatherWarningRoad.java        # 路段预警基类
│       │   ├── WeatherWarningChangeLog.java            # 修改日志模型
│       │   ├── base/BaseWeatherWarningChangeLog.java   # 修改日志基类
│       │   ├── WeatherTrafficControlInfo.java          # 管控信息模型
│       │   ├── base/BaseWeatherTrafficControlInfo.java # 管控信息基类
│       │   ├── CallRecordWeatherWarning.java           # 叫应记录模型
│       │   ├── base/BaseCallRecordWeatherWarning.java  # 叫应记录基类
│       │   ├── RoadArea.java                           # 路段区域模型
│       │   ├── base/BaseRoadArea.java                  # 路段区域基类
│       │   ├── PatrolMonitorStation.java               # 巡查监控站模型
│       │   └── base/BasePatrolMonitorStation.java      # 巡查监控站基类
│       └── service/                      # 基础服务
│           ├── PatrolMonitorStationService.java        # 巡查监控站服务接口
│           └── impl/PatrolMonitorStationServiceImpl.java # 巡查监控站服务实现
│
└── common/                               # 公共模块
    └── src/main/java/com/shouxun/common/
        ├── db/                           # 数据库工具类(MyDb)
        ├── export/                       # 导出工具类(ExportHelper)
        ├── validator/                    # 校验工具类(RequireValidator)
        └── kafka/                        # Kafka消息队列(EventDataProducer)
```

### 6.2 核心类说明

| 类名 | 路径 | 说明 | 关键方法 |
|------|------|------|----------|
| WeatherWarningController | biz-web/weatherwarning/controller/ | 总中心预警控制器 | report, extReport, handle, detail, modify, changeLog, groupByLevel, export, list, countDashBoard |
| WeatherWarningRoadController | biz-web/weatherwarning/controller/ | 路段预警控制器 | report, setPatrol, modify, changeLog, handle, revoke, response, terminate, ignored, detail, list, count, groupByRoadLevel, associateEvent |
| WeatherTrafficControlInfoController | biz-web/weatherwarning/controller/ | 管控信息控制器 | delete, list, save |
| WeatherWarningService | biz-web/weatherwarning/service/ | 总中心预警服务接口 | report, terminate, modify, getChangeLogList, extReport, handle, detail |
| WeatherWarningServiceImpl | biz-web/weatherwarning/service/impl/ | 总中心预警服务实现 | 上报、处置、修改等核心逻辑，含Kafka推送、WebSocket通知 |
| WeatherWarningRoadService | biz-web/weatherwarning/service/ | 路段预警服务接口 | report, setPatrol, handle, response, revoke, terminate, ignored, modify, getChangeLogList, detail |
| WeatherWarningRoadServiceImpl | biz-web/weatherwarning/service/impl/ | 路段预警服务实现 | 响应、处置、撤销、结束、忽略等逻辑 |
| CallRecordWeatherWarningService | biz-web/weatherwarning/service/ | 叫应记录服务接口 | CRUD基础操作 |
| CallRecordWeatherWarningServiceImpl | biz-web/weatherwarning/service/impl/ | 叫应记录服务实现 | JbootServiceBase默认实现 |
| WeatherWarningEnum | biz-web/weatherwarning/ | 所有枚举定义 | 13个枚举类，含convertEnumCodeToDesc方法 |
| WeatherWarning | base-generation/oracle/model/ | 总中心预警数据模型 | 继承BaseWeatherWarning |
| WeatherWarningRoad | base-generation/oracle/model/ | 路段预警数据模型 | 继承BaseWeatherWarningRoad |
| WeatherWarningChangeLog | base-generation/oracle/model/ | 修改日志数据模型 | 记录预警修改历史 |
| WeatherTrafficControlInfo | base-generation/oracle/model/ | 管控信息数据模型 | 记录交通管控措施 |
| RoadArea | base-generation/oracle/model/ | 路段区域数据模型 | 继承BaseRoadArea |
| PatrolMonitorStation | base-generation/oracle/model/ | 巡查监控站数据模型 | 继承BasePatrolMonitorStation |
| CallRecordWeatherWarning | base-generation/oracle/model/ | 叫应记录数据模型 | 继承BaseCallRecordWeatherWarning |
| RoadAreaService | biz-web/roadarea/service/ | 路段区域服务接口 | list, listForRoad |
| RoadAreaServiceImpl | biz-web/roadarea/service/impl/ | 路段区域服务实现 | 按行政区/组织查询路段 |
| PatrolMonitorStationService | base-generation/oracle/service/ | 巡查监控站服务接口 | 基础CRUD操作 |
| WeatherWarningTask | biz-web/common/task/ | 巡查数据同步定时任务 | @FixedDelay(period=5*60秒) |
| WeatherWarningEndTask | biz-web/common/task/ | 预警结束通知定时任务 | @FixedDelay(period=120秒) |

### 6.3 数据流转

```
外部系统(气象部门)
        ↓
    /weather-warning/report (总中心上报)
        ↓
  WEATHER_WARNING表 (总中心预警主记录)
        ↓
    自动拆分到各路段
        ↓
  WEATHER_WARNING_ROAD表 (按路段生成预警记录)
        ↓
    Kafka消息推送(按路段topic)
        ↓
    WebSocket通知(总中心用户)
        ↓
    /weather-warning-road/response (路段响应)
        ↓
    /weather-warning-road/handle (路段处置)
        ↓
    /weather-warning-road/terminate (路段结束)
        ↓
  WEATHER_WARNING_CHANGE_LOG (记录所有修改操作)
        ↓
  WEATHER_TRAFFIC_CONTROL_INFO (管控信息)
        ↓
  WeatherWarningTask (定时同步巡查数据)
        ↓
  WeatherWarningEndTask (定时推送结束通知)
```

### 6.4 关联关系图

```mermaid
erDiagram
    WEATHER_WARNING ||--o{ WEATHER_WARNING_ROAD : "1:N"
    WEATHER_WARNING ||--o{ WEATHER_WARNING_CHANGE_LOG : "1:N"
    WEATHER_WARNING_ROAD ||--o{ WEATHER_TRAFFIC_CONTROL_INFO : "1:N"
    WEATHER_WARNING_ROAD }o--|| ROAD_AREA : "N:1"
    WEATHER_WARNING_ROAD }o--|| PATROL_MONITOR_STATION : "N:1"
    ROAD_AREA }o--|| PATROL_MONITOR_STATION : "N:1"
    WEATHER_WARNING_ROAD }o--|| EVENTINFO : "N:1"
    CALL_RECORD_WEATHER_WARNING }o--|| WEATHER_WARNING_ROAD : "N:1"
```

---

## 七、关键业务规则

### 7.1 响应超时规则

- 路段单位需在收到预警后 **5分钟** 内响应
- 超过5分钟未响应将被标记为"响应超时"
- 超时判断逻辑：`(CAST(NVL(RESPONSE_TIME, SYSTIMESTAMP) AS DATE) - CAST(FORWARD_TIME AS DATE)) > (5/1440)`
- 超时信息会在驾驶舱中高亮显示

### 7.2 预警状态计算规则

| 状态 | 条件 |
|------|------|
| NOT_RESPONDED | 存在路段未响应（RESPONSE_COUNT < TOTAL_COUNT） |
| IN_PROGRESS | 所有路段已响应，但未全部完成（COMPLETED_COUNT < TOTAL_COUNT 或 DISPOSAL_STAGE != COMPLETED 且 FORWARD_LEVEL = 'CENTER'） |
| FINISHED | 所有路段已完成，且总中心处置阶段为COMPLETED 或 FORWARD_LEVEL = 'ROAD' |

### 7.3 转发级别规则

- **CENTER**：总中心级预警，由总中心统一处置，路段仅查看
- **ROAD**：路段级预警，由各路段自行处置

### 7.4 数据权限规则

- 总中心可以查看所有路段的预警数据
- 路段单位只能查看本单位管辖范围内的预警数据
- 权限通过 ORG_ID 进行数据隔离

### 7.5 预警上报校验规则

| 校验项 | 规则 |
|--------|------|
| 预警结束时间 | 非连续降雨响应类型必须填写 |
| 路段信息 | 必须选择至少一个路段 |
| 行政区匹配 | 选择的路段必须属于指定的行政区划 |

### 7.6 修改权限规则

| 预警来源 | 可修改角色 | 修改时间限制 |
|----------|------------|-------------|
| 总中心上报（FORWARD_LEVEL=CENTER） | 总中心 | 预警结束时间前 |
| 路段上报（FORWARD_LEVEL=ROAD） | 上报预警的监控站 | 预警结束时间前 |

### 7.7 事件关联规则

- 一个预警只能关联一个事件
- 一个事件只能关联一个预警
- 关联后不允许重复关联

### 7.8 巡查队关联规则

- 总中心上报预警时，根据路段所属监控站自动关联巡查队
- 路段上报预警时，根据当前登录监控站自动关联巡查队
- 巡查队关联查询条件：MONITOR_STATION = 监控站名称 AND TYPE = '0'

### 7.9 信息发布渠道规则

- 新媒体、传统媒体、地图软件、行业窗口支持多值选择，用逗号分隔
- 查询时需对多值进行拆分、去重、合并操作

---

## 八、定时任务

### 8.1 WeatherWarningTask（巡查数据同步任务）

**执行频率**：每5分钟（@FixedDelay(period = 5 * 60)）

**执行逻辑**：
1. 查询条件：`PATROL_ID IS NOT NULL AND ADCODE IS NOT NULL AND (TERMINATE_TIME IS NULL OR TERMINATE_TIME >= SYSDATE - 2天)`
2. 调用巡查系统API获取巡查数据（分页查询，每页1000条）
3. 统计巡查数据：
   - 巡查次数（按patrolPlanId分组）
   - 巡查人数（按patrolUserName去重）
   - 巡查车辆数（统计plateNumberOne和plateNumberTwo）
   - 巡查里程（累加patrolMileage）
   - 发现问题数（累加abnormalPoints）
4. 更新路段预警记录的巡查统计字段
5. 检查巡查任务状态，设置SYNC_XUNCHA标志（0-未同步完成，1-已同步完成）

### 8.2 WeatherWarningEndTask（预警结束通知任务）

**执行频率**：每2分钟（@FixedDelay(period = 60 * 2)）

**执行逻辑**：
1. 查询条件：`WARNING_END_TIME <= 当前时间 AND END_NOTIFY IS NULL`
2. 推送WebSocket通知到总中心用户（机构ID: 1, be2a3ac3313e45b786578373e7ffee89）
3. 消息格式：`{"EVENT_TYPE": "warning_end", "data": 预警对象}`
4. 更新预警记录的END_NOTIFY字段为"Y"

---

## 九、运维信息

### 9.1 数据库配置

| 配置项 | 说明 |
|--------|------|
| 数据库类型 | Oracle |
| 表空间 | 需配置足够的表空间用于存储预警历史数据 |
| 字符集 | UTF-8 |
| 连接池 | 配置合理的连接池大小 |

### 9.2 定时任务控制

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| jboot.schedule.enable | 定时任务全局开关 | true（启用） |

> **注意**：测试环境需设置为 `false` 以禁用定时任务

### 9.3 监控指标

| 指标 | 说明 |
|------|------|
| 预警总数 | 当前系统中的预警数量 |
| 未响应预警数 | 超过响应时限未响应的预警数量 |
| 处置中预警数 | 正在处置中的预警数量 |
| 平均响应时间 | 各路段的平均响应时长 |
| 预警超时率 | 超时预警占总预警的比例 |
| 预警完成率 | 已完成预警占总预警的比例 |

### 9.4 接口限流

| 接口 | 限流规则 |
|------|----------|
| /weather-warning/list | 每分钟最多100次 |
| /weather-warning-road/list | 每分钟最多100次 |
| /weather-warning/export | 每分钟最多10次 |

### 9.5 数据备份

| 备份项 | 频率 |
|--------|------|
| WEATHER_WARNING | 每日全量备份 |
| WEATHER_WARNING_ROAD | 每日全量备份 |
| WEATHER_WARNING_CHANGE_LOG | 每日全量备份 |

### 9.6 Kafka配置

| 配置项 | 说明 |
|--------|------|
| TOPIC | 按路段配置，通过ROAD_NAME表关联 |
| 消息类型 | KafkaConstant.WEATHER |
| 序列化方式 | JSON格式，Timestamp使用"yyyy-MM-dd HH:mm:ss"格式 |

### 9.7 WebSocket配置

| 配置项 | 说明 |
|--------|------|
| 通知对象 | 总中心监控用户（机构ID: 1）、高速集团用户（机构ID: be2a3ac3313e45b786578373e7ffee89） |
| 消息类型 | weather（新预警）、warning_end（预警结束） |

---

## 十、文件清单

### 10.1 核心模块文件

| 文件 | 路径 | 说明 |
|------|------|------|
| WeatherWarningEnum.java | biz-web/src/main/java/com/shouxun/weatherwarning/ | 枚举定义(13个枚举) |
| WeatherWarningController.java | biz-web/src/main/java/com/shouxun/weatherwarning/controller/ | 总中心预警控制器(10个接口) |
| WeatherWarningRoadController.java | biz-web/src/main/java/com/shouxun/weatherwarning/controller/ | 路段预警控制器(14个接口) |
| WeatherTrafficControlInfoController.java | biz-web/src/main/java/com/shouxun/weatherwarning/controller/ | 管控信息控制器(3个接口) |
| WeatherWarningService.java | biz-web/src/main/java/com/shouxun/weatherwarning/service/ | 总中心预警服务接口 |
| WeatherWarningRoadService.java | biz-web/src/main/java/com/shouxun/weatherwarning/service/ | 路段预警服务接口 |
| CallRecordWeatherWarningService.java | biz-web/src/main/java/com/shouxun/weatherwarning/service/ | 叫应记录服务接口 |
| WeatherWarningServiceImpl.java | biz-web/src/main/java/com/shouxun/weatherwarning/service/impl/ | 总中心预警服务实现 |
| WeatherWarningRoadServiceImpl.java | biz-web/src/main/java/com/shouxun/weatherwarning/service/impl/ | 路段预警服务实现 |
| CallRecordWeatherWarningServiceImpl.java | biz-web/src/main/java/com/shouxun/weatherwarning/service/impl/ | 叫应记录服务实现 |
| WeatherWarningDto.java | biz-web/src/main/java/com/shouxun/weatherwarning/dto/ | 总中心预警参数DTO |
| WeatherWarningRoadDto.java | biz-web/src/main/java/com/shouxun/weatherwarning/dto/ | 路段预警参数DTO |
| WeatherWarningExportDto.java | biz-web/src/main/java/com/shouxun/weatherwarning/dto/ | 导出数据结构 |
| WeatherWarningTask.java | biz-web/src/main/java/com/shouxun/common/task/ | 巡查数据同步定时任务 |
| WeatherWarningEndTask.java | biz-web/src/main/java/com/shouxun/common/task/ | 预警结束通知定时任务 |

### 10.2 数据模型文件

| 文件 | 路径 | 说明 |
|------|------|------|
| WeatherWarning.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 总中心预警模型 |
| BaseWeatherWarning.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 总中心预警基类 |
| WeatherWarningRoad.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 路段预警模型 |
| BaseWeatherWarningRoad.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 路段预警基类 |
| WeatherWarningChangeLog.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 修改日志模型 |
| BaseWeatherWarningChangeLog.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 修改日志基类 |
| WeatherTrafficControlInfo.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 管控信息模型 |
| BaseWeatherTrafficControlInfo.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 管控信息基类 |
| CallRecordWeatherWarning.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 叫应记录模型 |
| BaseCallRecordWeatherWarning.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 叫应记录基类 |
| RoadArea.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 路段区域模型 |
| BaseRoadArea.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 路段区域基类 |
| PatrolMonitorStation.java | base-generation/src/main/java/com/shouxun/oracle/model/ | 巡查监控站模型 |
| BasePatrolMonitorStation.java | base-generation/src/main/java/com/shouxun/oracle/model/base/ | 巡查监控站基类 |

### 10.3 路段区域模块文件

| 文件 | 路径 | 说明 |
|------|------|------|
| RoadAreaController.java | biz-web/src/main/java/com/shouxun/roadarea/controller/ | 路段区域控制器(2个接口) |
| RoadAreaService.java | biz-web/src/main/java/com/shouxun/roadarea/service/ | 路段区域服务接口 |
| RoadAreaServiceImpl.java | biz-web/src/main/java/com/shouxun/roadarea/service/impl/ | 路段区域服务实现 |
| RoadAreaDto.java | biz-web/src/main/java/com/shouxun/roadarea/dto/ | 路段区域参数DTO |

### 10.4 基础服务文件

| 文件 | 路径 | 说明 |
|------|------|------|
| PatrolMonitorStationService.java | base-generation/src/main/java/com/shouxun/oracle/service/ | 巡查监控站服务接口 |
| PatrolMonitorStationServiceImpl.java | base-generation/src/main/java/com/shouxun/oracle/service/impl/ | 巡查监控站服务实现 |

---

## 十一、附录

### 11.1 预警上报流程SQL逻辑

**总中心上报时查询路段所属监控站**：
```sql
SELECT DISTINCT TRIM(REGEXP_SUBSTR(b.ROAD_IDS, '[^,]+', 1, LEVEL)) AS road_id, b.NAME
FROM SYS_ORG_INFO b
WHERE b.COMPANY_ID IS NOT NULL AND b.TYPE = 2
CONNECT BY LEVEL <= REGEXP_COUNT(b.ROAD_IDS, ',') + 1
    AND PRIOR b.ID = b.ID
    AND PRIOR SYS_GUID() IS NOT NULL
WHERE t.road_id IN (?)
```

**获取路段Kafka Topic**：
```sql
SELECT tag.ROAD_ID, LISTAGG(d.TOPIC, ',') WITHIN GROUP (ORDER BY d.TOPIC) AS TOPICS
FROM (
    SELECT ID, TRIM(REGEXP_SUBSTR(ROAD_IDS, '[^,]+', 1, LEVEL)) AS ROAD_ID, ROAD_CODE
    FROM SYS_ORG_INFO
    WHERE ROAD_CODE IS NOT NULL
    CONNECT BY LEVEL <= LENGTH(REGEXP_REPLACE(ROAD_IDS, '[^,]+')) + 1
        AND PRIOR ID = ID
        AND PRIOR SYS_GUID() IS NOT NULL
) tag
LEFT JOIN ROAD_NAME d ON tag.ROAD_CODE = d.ROAD_ID
WHERE d.TOPIC IS NOT NULL AND tag.ROAD_ID IN (?)
GROUP BY tag.ROAD_ID
```

### 11.2 预警详情汇总SQL逻辑

**汇总路段预警数据**（使用ROLLUP实现分组汇总）：
```sql
SELECT
    CASE WHEN a.ROAD_ID IS NULL THEN '汇总' ELSE MAX(a.ROAD_NAME) END AS ROAD_NAME,
    MAX(a.ADMIN_LEVEL) AS ADMIN_LEVEL,
    MAX(a.id) AS ID,
    SUM(a.CLOSED_TOLLS) AS CLOSED_TOLLS,
    SUM(a.NIGHT_CLOSED_ROADS) AS NIGHT_CLOSED_ROADS,
    SUM(a.MAINLINE_CLOSED_ROADS) AS MAINLINE_CLOSED_ROADS,
    SUM(a.PATROL_PERSON_COUNT) AS PATROL_PERSON_COUNT,
    SUM(a.PATROL_VEHICLE_COUNT) AS PATROL_VEHICLE_COUNT,
    SUM(a.PROBLEM_FOUND_COUNT) AS PROBLEM_FOUND_COUNT,
    SUM(a.PATROL_MILEAGE_KM) AS PATROL_MILEAGE_KM,
    SUM(a.PATROL_TIMES) AS PATROL_TIMES,
    LISTAGG(NEW_MEDIA, ',') WITHIN GROUP (ORDER BY NEW_MEDIA) AS NEW_MEDIA,
    LISTAGG(TRADITIONAL_MEDIA, ',') WITHIN GROUP (ORDER BY TRADITIONAL_MEDIA) AS TRADITIONAL_MEDIA
FROM WEATHER_WARNING_ROAD a
WHERE a.WARNING_ID = ?
GROUP BY ROLLUP(a.ROAD_ID)
ORDER BY CASE WHEN a.ROAD_ID IS NULL THEN 1 ELSE 0 END, a.ROAD_ID
```

### 11.3 常见错误码

| 错误码 | 错误信息 | 原因 |
|--------|----------|------|
| - | 预警结束时间不能为空 | 非连续降雨响应类型未填写预警结束时间 |
| - | 请选择路段 | 路段信息列表为空 |
| - | 请选择正确的路段 | 路段ID为空 |
| - | 没有找到区县包含的路段 | 行政区代码错误或未维护路段 |
| - | 当前监控站未维护巡查队 | PATROL_MONITOR_STATION表中未配置巡查队 |
| - | 选择的巡查队不存在 | 巡查队ID在EventOrderUnit表中不存在 |
| - | 预警已结束，不可修改 | 超过预警结束时间 |
| - | 预警已完结，不可修改 | 处置阶段为COMPLETED |
| - | 当前状态不能填报 | 不在RESPONDED或DISPOSAL状态 |
| - | 当前状态不能结束 | 不在DISPOSAL状态 |

### 11.4 关联系统

| 系统 | 接口/服务 | 用途 |
|------|-----------|------|
| 巡查系统 | XunchaService.patrolList() | 获取巡查数据同步到预警记录 |
| 事件系统 | EventDataProducer | 推送Kafka消息 |
| WebSocket服务 | EventWebSocketServer | 推送实时通知 |
| 用户服务 | AccountService | 获取用户信息 |
| 机构服务 | SysOrgInfoService | 获取机构信息 |
| 路段信息服务 | RoadInfoService | 获取路段信息 |
| 监控站服务 | PatrolMonitorStationService | 获取巡查监控站信息 |
| 队伍服务 | EventOrderUnitService | 校验巡查队是否存在 |

### 11.5 接口权限矩阵

| 接口 | 总中心 | 路段单位 |
|------|--------|----------|
| /weather-warning/report | ✅ | ❌ |
| /weather-warning/extReport | ✅ | ❌ |
| /weather-warning/handle | ✅ | ❌ |
| /weather-warning/detail | ✅ | ✅(仅本路段) |
| /weather-warning/modify | ✅ | ❌ |
| /weather-warning/list | ✅ | ❌ |
| /weather-warning-road/report | ❌ | ✅ |
| /weather-warning-road/setPatrol | ❌ | ✅ |
| /weather-warning-road/handle | ❌ | ✅ |
| /weather-warning-road/response | ❌ | ✅ |
| /weather-warning-road/terminate | ❌ | ✅ |
| /weather-warning-road/ignored | ❌ | ✅ |
| /weather-warning-road/modify | ❌ | ✅(仅自己上报的) |
| /weather-warning-road/list | ❌ | ✅(仅本路段) |
| /weather-warning/traffic-control/* | ✅ | ✅(仅本路段) |
| /road-area/* | ✅ | ✅ |

---

*文档版本：v3.0 | 最后更新：2026-07-21*