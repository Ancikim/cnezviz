# 来源与许可说明

本集成（显示名称「萤石C6C」，domain `cnezviz`）是 `liuzexier/ezviz_cn` v0.0.20 的独立打包版本，仅供个人在 Home Assistant 中连接萤石云中国区账号使用。

- 上游项目：https://github.com/liuzexier/ezviz_cn
- 上游说明：基于 Home Assistant 官方 `ezviz` 集成修改，默认接入 `api.ys7.com`
- 本版本改动：更换集成 domain/名称、内置 `paho-mqtt`、用 `cryptography` 兼容层替代 `pycryptodome`、改用官方萤石图标、中文化配置文案

上游仓库未声明开源许可证。**请勿将本包用于商业分发或公开上架**；如需再分发，请先联系上游作者取得授权。

## 第三方组件

- `paho-mqtt` 2.1.0：Eclipse Public License 2.0 / Eclipse Distribution License 1.0，许可证见 `vendor/LICENSE-paho-mqtt.txt`
- `requests`、`cryptography`：由 Home Assistant 自带，不随本包分发
- `ffmpeg`：由 Home Assistant 的 `ffmpeg` 集成提供

## 商标

EZVIZ、萤石及萤石四瓣标志归杭州萤石网络股份有限公司所有。本包使用官方标志仅用于标识所兼容的设备品牌，不代表萤石官方认可或支持本集成。
