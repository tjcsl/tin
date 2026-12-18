import logging
import os
import subprocess
import tempfile
from pathlib import Path

import mosspy
from celery import shared_task
from django.conf import settings
from django.utils.text import slugify

from ..submissions.models import PublishedSubmission, Submission
from .models import JPlagResult, MossResult

logger = logging.getLogger(__name__)


@shared_task
def run_moss(moss_result_id):
    moss_result = MossResult.objects.get(id=moss_result_id)
    assignment = moss_result.assignment

    if moss_result.period:
        students = moss_result.period.students.all()
    else:
        students = assignment.course.students.all()

    download_folder = moss_result.download_folder
    os.makedirs(download_folder, mode=0o755, exist_ok=True)

    extension = moss_result.extension

    runner = mosspy.Moss(moss_result.user_id, moss_result.language)

    if moss_result.base_file:
        runner.addBaseFile(moss_result.base_file.read())

    moss_result.status = "Collecting student code..."
    moss_result.save()

    for student in students:
        submissions = Submission.objects.filter(student=student, assignment=assignment)
        latest_submission = submissions.latest() if submissions else None
        publishes = PublishedSubmission.objects.filter(student=student, assignment=assignment)
        published_submission = publishes.latest().submission if publishes else latest_submission
        if published_submission is not None:
            file_with_header = published_submission.file_text_with_header
            with open(os.path.join(download_folder, f"{student.username}.{extension}"), "w") as f:
                f.write(file_with_header)
            runner.addFile(
                os.path.join(download_folder, f"{student.username}.{extension}"),
                f"{student.first_name}_{student.last_name}",
            )

    moss_result.status = "Uploading code to Moss..."
    moss_result.save()

    try:
        url = runner.send()
        moss_result.url = url
        moss_result.status = "Done"
    except ConnectionResetError, BrokenPipeError:
        moss_result.status = "Invalid Moss User ID"
    except ConnectionError:
        moss_result.status = "Connection refused"
    finally:
        moss_result.save()


@shared_task
def run_jplag(result_id):
    result = JPlagResult.objects.get(pk=result_id)
    assignment = result.assignment
    students = result.period.students.all() if result.period else assignment.course.students.all()
    result.status = "Collecting student code..."
    result.save(update_fields=["status"])
    try:
        with tempfile.TemporaryDirectory(prefix="jplag-") as directory:
            root = Path(directory)
            submissions = root / "submissions"
            submissions.mkdir()
            count = 0
            for student in students:
                published = (
                    PublishedSubmission.objects.filter(student=student, assignment=assignment)
                    .order_by("-submission__date_submitted")
                    .first()
                )
                submission = (
                    published.submission
                    if published
                    else Submission.objects.filter(student=student, assignment=assignment)
                    .order_by("-date_submitted")
                    .first()
                )
                if submission is None or not submission.file:
                    continue
                folder = submissions / f"{slugify(student.username)}-{student.pk}"
                folder.mkdir()
                (folder / f"submission.{result.extension}").write_bytes(
                    Path(submission.backup_file_path).read_bytes()
                )
                count += 1
            if count < 2:
                result.status = "At least two submissions are required."
                result.save(update_fields=["status"])
                return
            report = root / "report.jplag"
            command = [
                "java",
                "-jar",
                settings.JPLAG_JAR_PATH,
                "--mode",
                "RUN",
                "-l",
                result.language,
                "-r",
                str(report),
            ]
            if result.base_code is not None:
                base = root / "base"
                base.mkdir()
                (base / f"base.{result.extension}").write_bytes(result.base_code)
                command.extend(["--base-code", str(base)])
            command.append(str(submissions))
            result.status = "Comparing submissions..."
            result.save(update_fields=["status"])
            subprocess.run(
                command,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=600,
            )
            result.report = report.read_bytes()
            result.status = "Done"
    except (OSError, subprocess.SubprocessError) as error:
        logger.exception("JPlag run %s failed: %s", result_id, getattr(error, "stdout", ""))
        result.status = "JPlag failed. See worker logs for details."
    result.save(update_fields=["status", "report"])
