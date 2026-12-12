from better_bing_image_downloader import downloader

# Basic usage
#downloader("cozy bedroom ideas", limit=50)

# Advanced usage
downloader(
    query="how to connect a car battery charger correctly",
    limit=10,
    output_dir="my_images",
    adult_filter_off=True,
    force_replace=False,
    timeout=60,
    filter="photo",  # Options: "line", "photo", "clipart", "gif", "transparent"
    verbose=True,
    badsites=["stock.adobe.com", "shutterstock.com"],
    name="CarBatteryCharger",
    max_workers=8  # Parallel downloads
)