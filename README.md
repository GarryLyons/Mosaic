# Photo Mosaic Generator

A Python desktop application that creates photo mosaics. A photo mosaic is an image comprised of hundreds or thousands of smaller photos (tiles) that, when viewed from a distance, resemble a larger target image.

## Features
- **Easy-to-use GUI** built with Tkinter.
- **Drag-and-drop support** for selecting target images and source folders (requires `tkinterdnd2`).
- Configurable settings: tile size, output resolution, image reuse rules, and original image overlay blending for better recognizability.
- High-performance, responsive UI via background threading.
- Progress visualization and status updates.
- In-app thumbnail preview of the generated result.
- Save to high-resolution PNG or JPEG.

## Prerequisites
- Python 3.8+

## Setup & Run

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the applicaiton:**
   ```bash
   python main.py
   ```

## Usage
1. Open the application and choose a **Target Image**. This is the image you want to recreate as a mosaic.
2. Choose a **Source Folder**. This folder should contain many different photos (jpg, png, webp). The more varied the photos, the better the final mosaic will look.
3. (Optional) Choose an **Output File** path where the finished high-res result will be saved.
4. Tweak **Settings**:
   - **Tile Size**: Dimensions of each small picture in the mosaic.
   - **Output Width**: Width in pixels of the final generated image.
   - **Reuse Source Images**: If enabled, the same source photo can be used multiple times. If disabled, each source photo will be used at most once (assuming there are enough source photos).
   - **Overlay Original**: Blends the original target image thinly over the mosaic. This can dramatically help the recognizability of the main subject.
5. Click **Generate Mosaic**. Wait for the process to finish.
6. Once complete, click **Save Result** if you haven't yet specified an output path, or to re-save.

## Code Structure
- `main.py`: Entry point.
- `app.py`: Tkinter UI layout and threading logic.
- `image_loader.py`: Scans and loads thousands of source images, creating cropped thumbnails and computing average colors.
- `mosaic_generator.py`: Runs the core logic—divides the target into a grid, matches tiles using Euclidean color distance, and composites the final result.
- `exporter.py`: Simple utility for saving PIL images to disk.
