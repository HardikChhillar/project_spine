# Colab: your steps

Use this when you have many photos or a site video. For a few photos you do not need it: Spine's own Kaya works on this Mac.

1. In Spine open **Site > Colab report** and click **Download the notebook**. (The file is also here: `colab/site_vision.ipynb`.)
2. Open https://colab.research.google.com and choose **File > Upload notebook**. Pick `site_vision.ipynb`.
3. Choose **Runtime > Change runtime type > T4 GPU > Save**.
4. Run the cells from top to bottom with the play button. Cell 3 asks for your photos. Choose the zip from Spine (Site > Colab report > **Photos with faces hidden**), or one video.
5. The last cell downloads `site_report.zip`.
6. In Spine open **Site > Colab report > Bring in report** and choose that zip.
7. Answer **Yes** or **No** for each finding. A fault you confirm goes to the snag list in Bills & Handover.

**Privacy:** the photos go to Google while the notebook runs. Spine's zip has the faces hidden. A video, or photos from elsewhere, still show faces: leave out people, number plates and private papers.

**Limits:** up to 60 photos in one go. It suggests what is in a photo. It does not measure, and its counts never change the store.

**If a cell shows a red error,** copy the last lines of the error and send them to Claude.
