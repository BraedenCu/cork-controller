FROM debian:trixie-slim

# FLIR Firefly S is a USB3 Vision camera: Aravis speaks that protocol over libusb.
# OpenCV is pinned below 5: OpenCV 5 can no longer load TensorFlow models.
RUN apt-get update && apt-get install -y --no-install-recommends \
      gir1.2-aravis-0.8 python3-gi python3-pip ca-certificates curl \
    && pip install --no-cache-dir --break-system-packages \
      "opencv-python-headless>=4.10,<5" numpy \
    && rm -rf /var/lib/apt/lists/*

# Off-the-shelf dog detector: MobileNet-SSD v2 trained on COCO (TensorFlow model
# zoo) plus OpenCV's matching graph config, both pinned by checksum.
RUN mkdir /models && cd /models \
    && curl -fsSL -o m.tgz http://download.tensorflow.org/models/object_detection/ssd_mobilenet_v2_coco_2018_03_29.tar.gz \
    && echo "b9380178b2e35333f1a735e39745928488bdabeb9ed20bc6fa07af8172cb5adc  m.tgz" | sha256sum -c - \
    && tar xzf m.tgz --strip-components=1 ssd_mobilenet_v2_coco_2018_03_29/frozen_inference_graph.pb \
    && rm m.tgz \
    && curl -fsSL -o graph.pbtxt https://raw.githubusercontent.com/opencv/opencv_extra/4.x/testdata/dnn/ssd_mobilenet_v2_coco_2018_03_29.pbtxt \
    && echo "cfbecf9447c384403ef5cf695f4cd0bb4840c1312938280350639a9a8e82d303  graph.pbtxt" | sha256sum -c -

ENV PYTHONUNBUFFERED=1
COPY stream.py detect.py start.sh /
CMD ["/start.sh"]
