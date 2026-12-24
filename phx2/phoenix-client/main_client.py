from getpass import getpass

from agent_core import LocalCodingSandbox, PhoenixClientAgent, SocialMediaManager
from client_privacy import LocalPrivacyVault, PhoenixLocalMemory


def main() -> None:
    passphrase = getpass("Vault passphrase (not sent to server): ")
    vault = LocalPrivacyVault(passphrase=passphrase, storage_path="phoenix_vault.enc")
    memory = PhoenixLocalMemory(vault=vault)
    agent = PhoenixClientAgent(memory=memory)

    print("=== تست نوبت اول: درخواست برنامه بدنسازی ===")
    r1 = agent.handle_turn("می‌خوام برنامه بدنسازی برای عضله‌سازی توی باشگاه برام بنویسی")
    print(r1.response_text)

    print("\n=== تست نوبت دوم: تکمیل اطلاعات ناقص ===")
    r2 = agent.handle_turn("۴ روز در هفته وقت دارم و هیچ آسیب‌دیدگی ندارم")
    print(r2.response_text)

    print("\n=== تست اجرای کد در Sandbox ===")
    sandbox = LocalCodingSandbox()
    exec_res = sandbox.run_python("print(sum(i * i for i in range(1, 6)))")
    print("Sandbox output:", exec_res.stdout.strip())

    print("\n=== تست پیش‌نویس شبکه اجتماعی با تأیید انسانی ===")
    social = SocialMediaManager()
    draft = social.create_draft("X", "post", "@phoenix_ai", "نسخه آزمایشی دستیار حریم‌محور فونیکس آماده شد!")
    print("Pending drafts:", len(social.list_pending()))
    # Demonstration prepares a draft only; it does not approve or send it.
    print("Approved:", draft.approved)


if __name__ == "__main__":
    main()