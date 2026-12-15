from core.ai_router import AIRouter
from core.ai_engine import AIEngine

def main():
    """Test fournisseur manuel ; aucune requete a l'import."""
    engine = AIEngine()
    router = AIRouter(engine)
    print(router.demander("Bonjour, réponds simplement : Jarvis fonctionne"))


if __name__ == "__main__":
    main()
