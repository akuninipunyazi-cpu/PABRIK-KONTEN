from app.config.settings import get_settings
from app.services.workflows import run_checkpointer_setup


def main() -> None:
    run_checkpointer_setup(get_settings())
    print("LangGraph PostgreSQL checkpoint tables are ready.")


if __name__ == "__main__":
    main()
