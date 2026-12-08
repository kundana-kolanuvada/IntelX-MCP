from graph.workflow import research_graph


def main():
    sample_text = """
    Artificial Intelligence is transforming healthcare.
    Machine learning models can help doctors detect diseases
    and improve medical diagnosis.

    This paper discusses the applications of deep learning
    in medical image analysis.
    """

    result = research_graph.invoke(
        {
            "query": "Read uploaded research paper",
            "task": "read",
            "context": {
                "extracted_text": sample_text,
                "filename": "sample_paper.pdf",
            },
        }
    )

    print("\nReader Agent Output:")
    print(result["output"])


if __name__ == "__main__":
    main()