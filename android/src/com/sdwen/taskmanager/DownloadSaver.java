package com.sdwen.taskmanager;

import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;

import java.io.OutputStream;

/**
 * 仅 Android 10（API 29）及以上会用到：把文本写进系统「下载」目录。
 * 独立成类是为了让低版本系统根本不去加载它（MediaStore.Downloads 在旧版本不存在）。
 */
final class DownloadSaver {

    private DownloadSaver() {
    }

    static boolean save(Context ctx, String fileName, String content) {
        try {
            ContentValues cv = new ContentValues();
            cv.put(MediaStore.MediaColumns.DISPLAY_NAME, fileName);
            cv.put(MediaStore.MediaColumns.MIME_TYPE, "application/json");
            cv.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);

            Uri uri = ctx.getContentResolver()
                    .insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
            if (uri == null) return false;

            OutputStream os = ctx.getContentResolver().openOutputStream(uri);
            if (os == null) return false;
            os.write(content.getBytes("UTF-8"));
            os.flush();
            os.close();
            return true;
        } catch (Exception e) {
            return false;
        }
    }
}
