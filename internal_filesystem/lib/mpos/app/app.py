import logging
import ujson

logger = logging.getLogger(__name__)

class App:
    def __init__(
        self,
        name="Unknown",
        publisher="Unknown",
        short_description="",
        long_description="",
        icon_url="",
        download_url="",
        fullname="Unknown",
        version="0.0.0",
        category="",
        activities=None,
        services=None,
        installed_path=None,
        icon_path="builtin/default_icon_64x64.png",
        icon_data=None,
        blur_hash=None,
        rating_average=None,
        rating_count=0,
        load_icons=True,
    ):
        self.name = name
        self.publisher = publisher
        self.short_description = short_description
        self.long_description = long_description
        self.icon_url = icon_url
        self.download_url = download_url
        self.fullname = fullname
        self.version = version
        self.categories = App._normalize_categories(category)
        self.activities = activities or []
        self.services = services or []
        self.installed_path = installed_path
        self.blur_hash = blur_hash
        self.icon_data = icon_data
        self.icon_path = icon_path
        self.rating_average = rating_average
        self.rating_count = rating_count
        self.main_launcher_activity = self._find_main_launcher_activity()
        if load_icons and self.fullname != "Unknown" and self.installed_path:
            self._load_icon_data()

    @property
    def category(self):
        return self.categories[0] if self.categories else ""

    def __str__(self):
        return f"App({self.name}, version {self.version}, {self.categories})"

    def _load_icon_data(self):
        print("App._load_icon_data: entered for", self.fullname)
        icon_name = "icon_64x64.png"
        flat_paths = [
            f"apps/{self.fullname}/{icon_name}",
            f"builtin/apps/{self.fullname}/{icon_name}",
            f"/builtin/apps/{self.fullname}/{icon_name}",
        ]
        for path_index, path in enumerate(flat_paths):
            print("App._load_icon_data: trying flat icon %d/%d for %s: %s" % (
                path_index + 1, len(flat_paths), self.fullname, path,
            ))
            self.icon_path, self.icon_data = App._try_load_icon_data(path)
            print("App._load_icon_data: flat icon attempt finished for", path)
            if self.icon_path:
                print("App._load_icon_data: found icon for", self.fullname, self.icon_path)
                return

        # Backward compatibility with the old nested icon layout.
        deprecated_paths = [
            f"apps/{self.fullname}/res/mipmap-mdpi/{icon_name}",
            f"builtin/apps/{self.fullname}/res/mipmap-mdpi/{icon_name}",
            f"/builtin/apps/{self.fullname}/res/mipmap-mdpi/{icon_name}",
        ]
        for path_index, path in enumerate(deprecated_paths):
            print("App._load_icon_data: trying legacy icon %d/%d for %s: %s" % (
                path_index + 1, len(deprecated_paths), self.fullname, path,
            ))
            self.icon_path, self.icon_data = App._try_load_icon_data(path)
            print("App._load_icon_data: legacy icon attempt finished for", path)
            if self.icon_path:
                logger.warning(
                    "Deprecated icon path: use %s instead of %s",
                    f"apps/{self.fullname}/{icon_name}",
                    path,
                )
                return

        print("App._load_icon_data: no icon found for", self.fullname)
        logger.info("Could not find icon for %s", self.fullname)

    def _find_main_launcher_activity(self):
        for act in self.activities:
            if not act.get("entrypoint") or not act.get("classname"):
                continue
            for f in act.get("intent_filters", []):
                if f.get("action") == "main" and f.get("category") == "launcher":
                    return act
        return None

    def is_valid_launcher(self):
        return "Launcher" in self.categories and self.main_launcher_activity

    @classmethod
    def from_manifest(cls, appdir):
        print("App.from_manifest: entered for", appdir)
        manifest_path = f"{appdir}/MANIFEST.JSON"
        deprecated_path = f"{appdir}/META-INF/MANIFEST.JSON"
        print("App.from_manifest: before constructing default App for", appdir)
        default = cls(installed_path=appdir)
        print("App.from_manifest: after constructing default App for", appdir)

        try:
            print("App.from_manifest: before opening manifest", manifest_path)
            with open(manifest_path, "r") as f:
                print("App.from_manifest: opened manifest", manifest_path)
                data = ujson.load(f)
                print("App.from_manifest: parsed manifest", manifest_path)
        except OSError:
            try:
                print("App.from_manifest: before opening legacy manifest", deprecated_path)
                with open(deprecated_path, "r") as f:
                    print("App.from_manifest: opened legacy manifest", deprecated_path)
                    data = ujson.load(f)
                    print("App.from_manifest: parsed legacy manifest", deprecated_path)
            except OSError:
                print("App.from_manifest: no manifest found for", appdir)
                return default
            logger.warning(
                "Deprecated manifest path: use %s instead of %s",
                manifest_path,
                deprecated_path,
            )

        if "categories" in data:
            raw_category = data["categories"]
        elif "category" in data:
            raw_category = data["category"]
        else:
            raw_category = default.category

        print("App.from_manifest: before constructing app from manifest", appdir)
        app = cls(
            name=data.get("name", default.name),
            publisher=data.get("publisher", default.publisher),
            short_description=data.get("short_description", default.short_description),
            long_description=data.get("long_description", default.long_description),
            icon_url=data.get("icon_url", default.icon_url),
            download_url=data.get("download_url", default.download_url),
            fullname=data.get("fullname", default.fullname),
            version=data.get("version", default.version),
            category=raw_category,
            activities=data.get("activities", default.activities),
            services=data.get("services", default.services),
            installed_path=appdir,
        )
        print("App.from_manifest: after constructing app from manifest", appdir, app.fullname)
        return app

    @classmethod
    def _normalize_categories(cls, category):
        if isinstance(category, list):
            return [cls._normalize_category(c) for c in category]
        if category:
            return [cls._normalize_category(category)]
        return []

    @staticmethod
    def _normalize_category(category):
        return category[0].upper() + category[1:].lower()

    @classmethod
    def _try_load_icon_data(self, icon_path):
        print("App._try_load_icon_data: before open", icon_path)
        try:
            with open(icon_path, 'rb') as f:
                print("App._try_load_icon_data: opened", icon_path)
                data = f.read()
                print("App._try_load_icon_data: read", len(data), "bytes from", icon_path)
                return icon_path, data
        except Exception as e:
            print("App._try_load_icon_data: failed", icon_path, e)
            return None, None
