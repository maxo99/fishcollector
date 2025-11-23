from markitdown import MarkItDown


def to_markdown(file_path: str):
    md = MarkItDown()
    result = md.convert(file_path)
    print(result.text_content)
    with open(file_path.replace(".docx", ".md"), "w") as f:
        f.write(result.text_content)


def main():
    to_markdown("data/68B-14.docx")


if __name__ == "__main__":
    main()
