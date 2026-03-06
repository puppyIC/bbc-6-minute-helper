import argparse
from bbc_download import (
    refresh_episode_cache,
    batch_download_covers,
    batch_download_pdfs,
    batch_download_audios,
)


def update_all():
    print("=" * 50)
    print("开始更新所有数据...")
    print("=" * 50)
    
    print("\n[1/4] 更新节目列表...")
    episodes = refresh_episode_cache(force=True)
    print(f"节目列表更新完成，共 {len(episodes)} 期")
    
    print("\n[2/4] 更新封面图片...")
    cover_success, cover_fail = batch_download_covers()
    print(f"封面更新完成: 成功 {cover_success}, 失败 {cover_fail}")
    
    print("\n[3/4] 更新PDF文件...")
    pdf_success, pdf_fail = batch_download_pdfs()
    print(f"PDF更新完成: 成功 {pdf_success}, 失败 {pdf_fail}")
    
    print("\n[4/4] 更新音频文件...")
    audio_success, audio_fail = batch_download_audios()
    print(f"音频更新完成: 成功 {audio_success}, 失败 {audio_fail}")
    
    print("\n" + "=" * 50)
    print("全部更新完成！")
    print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="BBC 6 Minute English 数据更新工具")
    parser.add_argument(
        "--episodes", "-e",
        action="store_true",
        help="只更新节目列表"
    )
    parser.add_argument(
        "--covers", "-c",
        action="store_true",
        help="只更新封面图片"
    )
    parser.add_argument(
        "--pdfs", "-p",
        action="store_true",
        help="只更新PDF文件"
    )
    parser.add_argument(
        "--audios", "-a",
        action="store_true",
        help="只更新音频文件"
    )
    
    args = parser.parse_args()
    
    if not any([args.episodes, args.covers, args.pdfs, args.audios]):
        update_all()
        return
    
    if args.episodes:
        print("[更新节目列表]")
        episodes = refresh_episode_cache(force=True)
        print(f"节目列表更新完成，共 {len(episodes)} 期")
    
    if args.covers:
        print("[更新封面图片]")
        success, fail = batch_download_covers()
        print(f"封面更新完成: 成功 {success}, 失败 {fail}")
    
    if args.pdfs:
        print("[更新PDF文件]")
        success, fail = batch_download_pdfs()
        print(f"PDF更新完成: 成功 {success}, 失败 {fail}")
    
    if args.audios:
        print("[更新音频文件]")
        success, fail = batch_download_audios()
        print(f"音频更新完成: 成功 {success}, 失败 {fail}")


if __name__ == "__main__":
    main()
