import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../models.dart';
import '../screens/check_pages.dart';
import '../screens/doc_type.dart';
import '../screens/scanner.dart';

Future<void> openScanner(BuildContext context) =>
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => const ScannerScreen()));

Future<void> pickFile(BuildContext context) async {
  // file_picker 13: static API; on Android the pick is copied into the app cache, so `path` is a real file.
  final picked = await FilePicker.pickFile(
    type: FileType.custom,
    allowedExtensions: ['pdf', 'doc', 'docx'],
  );
  final path = picked?.path;
  if (path == null || !context.mounted) return;
  Navigator.of(context).push(MaterialPageRoute(
    builder: (_) => DocTypeScreen(pages: [ScanPage(path: path, isFile: true)]),
  ));
}

Future<void> pickPhotos(BuildContext context) async {
  final files = await ImagePicker().pickMultiImage();
  if (files.isEmpty || !context.mounted) return;
  Navigator.of(context).push(MaterialPageRoute(
    builder: (_) => CheckPagesScreen(pages: [for (final f in files) ScanPage(path: f.path)]),
  ));
}
