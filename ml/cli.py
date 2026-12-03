import argparse


def main():
    parser = argparse.ArgumentParser(description="ContextIQ local ML pipeline")
    parser.add_argument("command", choices=["data", "train", "evaluate", "export-feedback", "train-ranker", "select-text", "select-audio", "asr-model"])
    parser.add_argument("--task", choices=["text", "audio", "all"], default="all")
    parser.add_argument("--audio-limit", type=int, default=40000)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--device", choices=["mps", "cpu"])
    parser.add_argument("--minutes", type=float, default=60, help="Total training time budget; stops at a batch boundary")
    parser.add_argument("--output")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--learning-rate", type=float, default=.001)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--asr-url", help="AI service URL for optional end-to-end WER evaluation")
    parser.add_argument("--database", help="SQLite path or postgresql:// connection URL; read-only export")
    args = parser.parse_args()
    if args.command == "asr-model":
        from ml.data import download_asr
        download_asr()
    elif args.command == "data":
        from ml.data import prepare_text, prepare_audio
        if args.task in ("all", "text"):
            prepare_text()
        if args.task in ("all", "audio"):
            prepare_audio(args.audio_limit)
    elif args.command == "train":
        from ml.train import train
        train(args.task, args.epochs, args.batch_size, args.device, args.minutes, args.output, args.seed,
              args.learning_rate, args.threads, args.patience)
    elif args.command == "evaluate":
        from ml.evaluate import evaluate
        evaluate(args.asr_url)
    elif args.command == "select-text":
        from ml.select import select_text
        select_text()
    elif args.command == "select-audio":
        from ml.select import select_audio
        select_audio()
    else:
        from ml.ranking import export_feedback, train_ranker
        if args.command == "export-feedback":
            export_feedback(args.database)
        else:
            train_ranker()


if __name__ == "__main__":
    main()
