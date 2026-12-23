"""영상 촬영용 로컬 서버. 평소 서버와 같고, 주인공 이용권만 다르게 시작할 수 있다.

cd backend && uv run python -m scripts.run_video_demo --register-live  # 온유를 직접 등록
uv run python -m scripts.run_video_demo --goal none                    # 목표를 안 정한 민지
"""

import argparse

from app import demo_story


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--register-live", action="store_true", help="온유 필라테스를 빼고 시작")
    goals = ["want_to_end", "continue_using", "none"]
    ap.add_argument("--goal", choices=goals, default="want_to_end")
    args = ap.parse_args()
    demo_story.skip_main = args.register_live
    demo_story.main_goal = None if args.goal == "none" else args.goal

    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
