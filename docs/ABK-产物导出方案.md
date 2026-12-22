# ABK 227 构建产物导出（待应用）

## 现状（证据）

- `.github/workflows/build.yml` 的“上传构建产物”步骤只上传 `*.bundle.zip`、`LICENSE`、`THIRD_PARTY_NOTICES.md`。
- run 50582133912 的 artifact 内容只有 `AnyKernel3.zip.bundle.zip` 与 `boot*.img.bundle.zip`。
- 编译命令两条路径：
  - `build/build.sh`：`LTO=thin BUILD_CONFIG=common/build.config.gki.aarch64 build/build.sh`，输出在 `out/<android>-<kernel>/dist/...`。
  - Bazel：`tools/bazel build ... //common:kernel_aarch64_dist`，输出在 `bazel-bin/common/kernel_aarch64/...`。
- workflow 编译前把 `BUILD_SYSTEM_DLKM=1` 改成 `0` 并删掉 `MODULES_ORDER=...` 行。是否会保留本模块 `=m` 生成的 `.ko`，需要首个真实构建日志确认。
- run 50582133912 的日志确认了 5.15 的 `build/build.sh` 路径：
  - 编译输出目录是 `O=$KERNEL_ROOT/out/android13-5.15/common`（`out/.../common/Makefile`、`Module.symvers` 在这里）；
  - `System.map`、`vmlinux.symvers` 被复制到 `out/android13-5.15/dist/`；
  - 模块 `SIGN` 后安装到 `out/android13-5.15/staging/lib/modules/5.15.227-android13-8-gcb2c70971551/kernel/...`；
  - 该次构建只出现 `zram.ko`、`zsmalloc.ko`，因为当时远端 module 还是旧的 `abk_rvh_slots`（只有 1 个 tracepoint 步），没有启用本模块的 `=m` 配置。

## 本模块需要导出的对象

- `oplus_bsp_sched_assist.ko`（`CONFIG_OPLUS_FEATURE_SCHED_ASSIST=m`）
- `oplus_bsp_frame_boost.ko`（`CONFIG_OPLUS_FEATURE_FRAME_BOOST=m`）
- `sched-walt.ko`（`CONFIG_SCHED_WALT=m`）
- `ua_cpu_ioctl.ko`（`CONFIG_UA_KERNEL_CPU_IOCTL=m`）
- `Module.symvers`（核对 CRC / 未解析符号）
- `System.map`（对照 227 导出符号）

## 需要的改动（示意，未应用到 ABK 仓库）

在 `.github/workflows/build.yml` 的“上传构建产物”（`upload-artifact@v6`，当前位于约 5020 行）之前增加收集步骤，并作为独立 artifact 上传：

```yaml
      - name: 导出外置模块构建产物
        if: always()
        run: |
          set -euo pipefail
          OUT="$GITHUB_WORKSPACE/ux-scheduler-artifacts"
          rm -rf "$OUT"
          mkdir -p "$OUT"
          for dir in "$KERNEL_ROOT/out" "$KERNEL_ROOT/bazel-bin"; do
            [ -d "$dir" ] || continue
            find "$dir" -type f \( \
              -name oplus_bsp_sched_assist.ko -o \
              -name oplus_bsp_frame_boost.ko -o \
              -name sched-walt.ko -o \
              -name ua_cpu_ioctl.ko -o \
              -name Module.symvers -o \
              -name System.map \
            \) -exec cp -t "$OUT" {} + || true
          done
          # 同名文件可能有多份（build 树 + staging/dist），保留一份即可；
          # 需要区分时把路径追加到文件名。
          ls -la "$OUT"
          test -f "$OUT/Module.symvers" || { echo "::error::缺少 Module.symvers"; exit 1; }
          for ko in oplus_bsp_sched_assist.ko oplus_bsp_frame_boost.ko sched-walt.ko ua_cpu_ioctl.ko; do
            test -f "$OUT/$ko" || echo "::warning::未生成 $ko（检查对应 CONFIG 与 Kconfig 依赖）"
          done

      - name: 上传外置模块构建产物
        if: always()
        uses: actions/upload-artifact@v6
        with:
          name: ux-scheduler-modules-${{ inputs.android_version }}-${{ inputs.kernel_version }}
          path: ux-scheduler-artifacts/
          if-no-files-found: warn
```

注意：

- 同名 `.ko` 可能在 build 树、`staging/` 与 `bazel-bin/` 各有一份，`cp -t` 会覆盖；若需严格区分，可加子目录或按路径前缀过滤。
- 该步骤不改变 ABK 的打包逻辑，只新增一个 artifact，不影响现有 boot/AnyKernel3 产物。
- 是否同时导出 `kheaders.tar.xz`（用于校验 hook 集合）可选；手机端 `/proc/config.gz` 与 `kheaders` 已能取得 227 基线。
- 拿到 `Module.symvers` 后先核对：`oplus_bsp_sched_assist.ko` 必须导出 `test_task_ux`、`should_ux_task_skip_cpu`、`should_ux_task_skip_eas`、`set_ux_task_to_prefer_cpu`、`oplus_check_preempt_wakeup`、`android_rvh_replace_next_task_fair_handler`、`task_tpd_mask`、`task_tpd_check`、`adjust_rt_lowest_mask`、`sa_skip_rt_sync`（`sched-walt.ko` 依赖它们），并且 `sched-walt.ko` 里不能出现未解析的 `qcom_cpufreq_get_cpu_cycle_counter`（gki_defconfig 中 `CONFIG_ARM_QCOM_CPUFREQ_HW` 未开时应走 `U64_MAX` 静态内联）。
