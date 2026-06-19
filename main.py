import asyncio
import os
from datetime import datetime
from pystyle import Colors, Colorate, Center
from checker import (
    BASE_URL,
    CONCURRENT_REQUESTS,
    SEMAPHORE_LIMIT,
    check_short_link,
    generate_code,
    make_session,
)
BATCHES = 50
OUTPUT_FILE = "valid_links.txt"
print_lock = asyncio.Lock()

async def log_result(status: str, short_link: str, detail: str | None):
    async with print_lock:
        ts = datetime.now().strftime("%H:%M:%S")
        if status == "valid":
            print(Colorate.Horizontal(
                Colors.green_to_white,
                f"[{ts}] [+] HIT        {short_link}",
            ))
            with open(OUTPUT_FILE, "a", encoding="utf-8") as f:
                f.write(detail + "\n")
        elif status == "false_positive":
            print(Colorate.Horizontal(
                Colors.yellow_to_red,
                f"[{ts}] [~] FALSE POS. {short_link} → {detail}",
            ))
        else:
            print(Colorate.Horizontal(
                Colors.red_to_black,
                f"[{ts}] [-] INVALID    {short_link}",
            ))

async def run_check(session, semaphore, short_link):
    status, link, detail = await check_short_link(session, semaphore, short_link)
    await log_result(status, link, detail)

async def main():
    os.system('title DeeForce - By @kyrazzx')
    os.system('cls' if os.name == 'nt' else 'clear')
    print(Center.XCenter(Colorate.Horizontal(Colors.blue_to_cyan, """
    ________               ___________                         
    \______ \   ____   ____\_   _____/__________   ____  ____  
    |    |  \_/ __ \_/ __ \|    __)/  _ \_  __ \_/ ___\/ __ \ 
    |    `   \  ___/\  ___/|     \(  <_> )  | \/\  \__\  ___/ 
    /_______  /\___  >\___  >___  / \____/|__|    \___  >___  >
            \/     \/     \/    \/                    \/    \/ 
                                        By @kyrazzx
    """)))
    print(Colorate.Horizontal(
        Colors.cyan_to_blue,
        f"[{datetime.now().strftime('%H:%M:%S')}] Starting checker...\n",
    ))
    semaphore = asyncio.Semaphore(SEMAPHORE_LIMIT)
    async with make_session() as session:
        for _ in range(BATCHES if BATCHES > 0 else 999_999):
            tasks = [
                run_check(session, semaphore, BASE_URL + generate_code())
                for _ in range(CONCURRENT_REQUESTS)
            ]
            await asyncio.gather(*tasks, return_exceptions=True)
            await asyncio.sleep(0.1)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(Colorate.Horizontal(Colors.red, "\n\nStopped by user."))
