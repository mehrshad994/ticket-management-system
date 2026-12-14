
import json
import sys

from ai.client import LLMClient

from utils.exceptions import LLMError


def main():

    try:
        client = LLMClient.from_environment()

    except LLMError as error:
        print(f"Configuration error: {error}")
        return 1

    try:
        print(f"Provider: {client.provider}")
        print(f"Model:    {client.model}")
        print("")

        try:
            models = client.list_models()

            free_models = [
                name for name in models
                if name.endswith(":free")
                or name.endswith("-free")
                or "/free/" in name
            ]

            print(f"Available models: {len(models)}")

            if free_models:
                print(f"Free models: {len(free_models)}")

                for name in free_models[:15]:
                    print(f"  - {name}")

            elif models:
                for name in models[:10]:
                    print(f"  - {name}")

            print("")

        except LLMError as error:
            print(f"Could not list models: {error}")
            print("")

        result = client.ping()

        print(json.dumps(result, indent=2, ensure_ascii=False))

    except LLMError as error:
        print(f"Request failed: {error}")
        return 1

    finally:
        client.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
