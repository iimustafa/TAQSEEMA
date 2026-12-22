"""A development-only commentary test, built from a clip Taqseema draws itself.

The clip is an animated pitch with a text card on screen at the moment of each event, so the event timeline is
true by construction: nothing is taken from a real match and no football event is invented about real people.
It is labelled as a demo everywhere. Re-running it does nothing unless --replace is given.
"""
import shutil
import subprocess
import tempfile

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from professionals.media import FONT, _shape
from professionals.models import CommentaryEvent, CommentaryTest

TITLE = "اختبار تجريبي: هجمة وهدف (للتطوير)"
W, H, FPS, LENGTH = 960, 540, 15, 30.0
# (seconds, kind, on-screen card, verified description, key moment)
EVENTS = [
    (3.0, "attack", "هجمة من الجناح الأيمن", "هجمة منظمة تبدأ من الجناح الأيمن", False),
    (8.0, "chance", "تسديدة قوية!", "تسديدة قوية من خارج المنطقة", True),
    (9.5, "save", "الحارس يصد!", "الحارس يصد التسديدة ويبعدها لركنية", False),
    (13.0, "corner", "ركنية", "ركلة ركنية من الجهة اليمنى", False),
    (18.0, "goal", "هدف!", "هدف بالرأس من الركنية الثانية", True),
    (24.0, "card", "بطاقة صفراء", "بطاقة صفراء بسبب تدخل متأخر", False),
]
# Ball path: (seconds, x, y) on the pitch, linearly interpolated.
PATH = [(0, 480, 270), (3, 640, 140), (7.5, 760, 220), (8, 880, 260), (9.5, 900, 300), (13, 940, 40),
        (17.5, 860, 250), (18, 925, 270), (21, 480, 270), (24, 420, 320), (30, 480, 270)]


def _ball(t):
    for (t0, x0, y0), (t1, x1, y1) in zip(PATH, PATH[1:]):
        if t0 <= t <= t1:
            k = (t - t0) / (t1 - t0) if t1 > t0 else 0
            return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
    return PATH[-1][1:]


def _pitch():
    image = Image.new("RGB", (W, H), (34, 120, 60))
    draw = ImageDraw.Draw(image)
    for i in range(0, W, 80):  # mowing stripes
        if (i // 80) % 2:
            draw.rectangle([i, 0, i + 79, H], fill=(38, 130, 66))
    line = (235, 245, 235)
    draw.rectangle([20, 20, W - 20, H - 20], outline=line, width=3)
    draw.line([W // 2, 20, W // 2, H - 20], fill=line, width=3)
    draw.ellipse([W // 2 - 60, H // 2 - 60, W // 2 + 60, H // 2 + 60], outline=line, width=3)
    draw.rectangle([20, 150, 170, H - 150], outline=line, width=3)  # penalty areas
    draw.rectangle([W - 170, 150, W - 20, H - 150], outline=line, width=3)
    draw.rectangle([10, 230, 20, 310], fill=line)  # goals
    draw.rectangle([W - 20, 230, W - 10, 310], fill=line)
    return image


def _frames():
    base = _pitch()
    big = ImageFont.truetype(FONT, 46)
    small = ImageFont.truetype(FONT, 20)
    tag = _shape("فيديو تجريبي من تقسيمة · للتطوير فقط")
    for n in range(int(LENGTH * FPS)):
        t = n / FPS
        frame = base.copy()
        draw = ImageDraw.Draw(frame)
        x, y = _ball(t)
        draw.ellipse([x - 11, y - 11, x + 11, y + 11], fill=(255, 255, 255), outline=(20, 20, 20), width=2)
        draw.rectangle([0, H - 34, W, H], fill=(10, 30, 18))
        draw.text((W - 16, H - 17), tag, font=small, fill=(200, 220, 205), anchor="rm")
        draw.text((16, H - 17), f"{int(t) // 60:02d}:{int(t) % 60:02d}", font=small, fill=(255, 255, 255), anchor="lm")
        for at, _kind, card, _desc, _key in EVENTS:
            if at <= t < at + 2.5:
                text = _shape(card)
                box = draw.textbbox((W // 2, 70), text, font=big, anchor="mm")
                draw.rounded_rectangle([box[0] - 24, box[1] - 14, box[2] + 24, box[3] + 14], radius=14, fill=(12, 20, 16))
                draw.text((W // 2, 70), text, font=big, fill=(110, 240, 170), anchor="mm")
        yield frame.tobytes()


def render(path):
    if not shutil.which("ffmpeg"):
        raise CommandError("ffmpeg مو مثبت.")
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
               "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "26",
               "-movflags", "+faststart", path]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    for frame in _frames():
        process.stdin.write(frame)
    process.stdin.close()
    if process.wait() != 0:
        raise CommandError("ffmpeg ما قدر يجهّز الفيديو.")


class Command(BaseCommand):
    help = "Create a clearly labelled demo commentary test from a clip Taqseema draws (development only)."

    def add_arguments(self, parser):
        parser.add_argument("--replace", action="store_true", help="Rebuild the demo clip and its events.")

    def handle(self, *args, replace=False, **options):
        test = CommentaryTest.objects.filter(title=TITLE).first()
        if test and not replace:
            self.stdout.write(f"demo test already exists: #{test.pk} (use --replace to rebuild)")
            return
        with tempfile.TemporaryDirectory() as folder:
            path = f"{folder}/demo.mp4"
            render(path)
            with transaction.atomic():
                if test is None:
                    test = CommentaryTest(title=TITLE)
                elif test.video:
                    test.video.delete(save=False)
                test.kind = CommentaryTest.TestKind.EVENTS
                test.description = ("مقطع تجريبي رسمته تقسيمة: ملعب وكرة، والبطاقة اللي تطلع فوق تقول وش صار. "
                                    "علّق على كل حدث لحظة ما يصير، وخلك متواصل بين الأحداث. للتطوير والتجربة بس.")
                test.video_duration = LENGTH
                test.license_note = "فيديو تجريبي مولّد آليًا من تقسيمة للتطوير، بدون لقطات أو حقوق لطرف ثالث."
                test.pass_score = 60
                test.timeline_verified = True  # the cards in the clip are generated from this exact timeline
                test.verified_at = timezone.now()
                test.is_active = True
                with open(path, "rb") as handle:
                    test.video.save("demo-commentary.mp4", File(handle), save=False)
                test.save()
                test.events.all().delete()
                CommentaryEvent.objects.bulk_create([
                    CommentaryEvent(test=test, kind=kind, at_seconds=at, window_seconds=6, description=desc, is_key=key)
                    for at, kind, _card, desc, key in EVENTS
                ])
        self.stdout.write(self.style.SUCCESS(f"demo commentary test ready: #{test.pk} → /pro/academy/commentary/{test.pk}/"))
