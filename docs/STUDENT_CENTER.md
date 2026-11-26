# 学生学习中心升级说明

## 本次功能

- 按当前课程查看个人学习档案统计：累计学习分钟/小时、学习记录次数、练习次数与练习平均分。
- 创建课程学习目标，可设置截止日期，并标记完成。
- 手动记录自主学习、复习、练习测验和 AI 问答活动，可记录时长；测验活动可选填 0–100 分。
- 查看当前课程最近 30 条学习活动。
- 数据通过 SQLite 持久化，数据库默认位于 `backend/storage/papers/student_center.sqlite3`。

## API

- `GET /api/student/dashboard?student_id=demo-student&course=Python%20程序设计`
- `POST /api/student/activities`
- `POST /api/student/goals`
- `PATCH /api/student/goals/{goal_id}/complete?student_id=demo-student`

活动请求示例：

```json
{
  "student_id": "demo-student",
  "course": "Python 程序设计",
  "kind": "quiz",
  "title": "完成列表与字典练习",
  "minutes": 25,
  "score": 90
}
```

目标请求示例：

```json
{
  "student_id": "demo-student",
  "course": "Python 程序设计",
  "title": "掌握列表、元组和字典",
  "target_date": "2026-12-05"
}
```

## 重要说明

当前是单机演示档案，前端暂用固定 `demo-student` 标识；这不是正式账号系统。正式上线前应接入登录认证，从 JWT 身份中获取 student_id，不能允许客户端任意指定他人 ID；还应增加教师/学生角色权限、数据导出、隐私政策和数据删除机制。学习时长目前来自用户手动记录，不是后台自动计时；练习分数也由用户手动填写，并非自动阅卷结果。
