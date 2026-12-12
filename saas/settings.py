"""Gateway-only deployment settings. Do not pass mail or payment keys to workspaces."""
from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from .plan_catalog import Plan, read_plans

EMAIL = re.compile(r'[a-z0-9][a-z0-9._+-]{0,63}@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+')


def secret(name):
    path = os.getenv(name + '_FILE', '').strip()
    if path:
        return Path(path).read_text(encoding='utf-8').strip()
    return os.getenv(name, '').strip()


@dataclass(frozen=True)
class Settings:
    plans: dict[str, Plan]
    signup: bool
    smtp_host: str
    smtp_port: int
    smtp_ssl: bool
    smtp_from: str
    smtp_user: str
    smtp_password: str = field(repr=False)
    totp: bytes = field(repr=False)
    payment: str
    instructions: str
    stripe_key: str = field(repr=False)
    stripe_signing: str = field(repr=False)

    def with_current_plans(self):
        return replace(self, plans=read_plans())

    @classmethod
    def load(cls, secure):
        plans = read_plans()
        signup = os.getenv('JHUB_SIGNUP', 'false').lower() == 'true'
        host = os.getenv('JHUB_SMTP_HOST', '').strip()
        sender = os.getenv('JHUB_SMTP_FROM', '').strip().lower()
        user = os.getenv('JHUB_SMTP_USER', '').strip()
        password = secret('JHUB_SMTP_PASSWORD')
        tls = os.getenv('JHUB_SMTP_TLS', 'starttls')
        port = int(os.getenv('JHUB_SMTP_PORT') or ('465' if tls == 'ssl' else '587'))
        if signup and not host:
            raise ValueError('自助注册需要配置 SMTP')
        if host and (not secure or not EMAIL.fullmatch(sender) or tls not in ('ssl', 'starttls')
                     or not 1 <= port <= 65535 or bool(user) != bool(password)):
            raise ValueError('请配置 HTTPS 来源、SMTP 发件地址、有效的 TLS 模式和配套的邮件凭据')
        mode = os.getenv('JHUB_PAYMENT', 'off')
        instructions = os.getenv('JHUB_TRANSFER_INSTRUCTIONS', '').strip()
        if mode not in ('off', 'transfer', 'stripe') or (mode == 'transfer' and not 1 <= len(instructions) <= 800):
            raise ValueError('支付方式应为 off、transfer（须设置收款说明）或 stripe')
        key = secret('JHUB_STRIPE_KEY')
        signing = secret('JHUB_STRIPE_WEBHOOK_SECRET')
        if mode == 'stripe' and (not secure or not key.startswith(('sk_test_', 'sk_live_', 'rk_test_', 'rk_live_'))
                                 or not signing.startswith('whsec_')):
            raise ValueError('Stripe 必须使用 HTTPS，并同时配置商户密钥与签名密钥')
        encoded = secret('JHUB_ADMIN_TOTP').upper().replace(' ', '').rstrip('=')
        if encoded and not re.fullmatch('[A-Z2-7]{32}', encoded):
            raise ValueError('JHUB_ADMIN_TOTP 需要 32 位 Base32 密钥')
        if (signup or (secure and mode != 'off')) and not encoded:
            raise ValueError('开放注册或公网收款前请先启用管理员动态口令')
        return cls(plans, signup, host, port, tls == 'ssl', sender, user, password,
                   base64.b32decode(encoded), mode, instructions, key, signing)
