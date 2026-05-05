import logging
from app import MosaicApp

def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    app = MosaicApp()
    app.mainloop()

if __name__ == "__main__":
    main()
