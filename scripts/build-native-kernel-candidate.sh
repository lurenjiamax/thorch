#!/usr/bin/env bash
# Native Thor candidate build from a consumed Git archive; never installs/reboots.
set -euo pipefail
work=${1:?Supply external build root}
release=${2:?Supply expected kernel release}
jobs=${THORCH_KERNEL_JOBS:-8}
[[ "$release" =~ ^[0-9]+\.[0-9]+\.[0-9]+-thorch[0-9]+$ ]]
[[ "$jobs" =~ ^[1-9][0-9]*$ ]]
source=$work/source
build=$work/build
dest=$work/artifacts
[[ $(uname -m) == aarch64 && $(id -un) == thorch ]]
mkdir -p "$build" "$dest/boot" "$dest/usr/lib" "$work/packages"
cp "$source/arch/arm64/configs/thorch_recovered_defconfig" "$build/.config"
"$source/scripts/config" --file "$build/.config" --set-str LOCALVERSION "-${release#*-}" \
  --disable LOCALVERSION_AUTO --module IIO_CONFIGFS --set-val PSTORE_DEFAULT_KMSG_BYTES 10240
unset LLVM LLVM_IAS
args=(-C "$source" O="$build" ARCH=arm64 CROSS_COMPILE= LOCALVERSION=)
make "${args[@]}" olddefconfig syncconfig
[[ $(make -s "${args[@]}" kernelrelease) == "$release" ]]
[[ $(gcc -dumpfullversion) == 16.* ]]
mapfile -t dtbs < <(find "$source/arch/arm64/boot/dts/qcom" -maxdepth 1 \
  -name 'qcs8550-*.dts' ! -name qcs8550-aim300-aiot.dts -printf 'qcom/%f\n' | sed 's/\.dts$/.dtb/' | sort)
echo '@@progress {"phase":"kernel","message":"Native GCC kernel and modules compilation"}'
make "${args[@]}" -j"$jobs" DTC_FLAGS=-@ Image modules "${dtbs[@]}"
make "${args[@]}" modules_prepare
make "${args[@]}" INSTALL_MOD_PATH="$dest" INSTALL_MOD_STRIP=1 modules_install
mv "$dest/lib/modules" "$dest/usr/lib/"
rmdir "$dest/lib"
cp "$build/arch/arm64/boot/Image" "$dest/boot/Image"
cp "$build/arch/arm64/boot/Image" "$dest/boot/KERNEL"
mkdir -p "$dest/boot/dtbs"
for dtb in "${dtbs[@]}"; do cp "$build/arch/arm64/boot/dts/$dtb" "$dest/boot/dtbs/"; done
cp -a /usr/share/thorch/rocknix/loader "$dest/boot/"
cp "$source/drivers/gpu/drm/panel/panel-thor-brightness-data.h" "$dest/backlight-lut.h"
printf 'Thor native kernel candidate %s\n' "$release" > "$dest/PROVENANCE"
cat "$work/source-identity" >> "$dest/PROVENANCE"
sha256sum "$build/.config" "$dest/boot/Image" "$dest/backlight-lut.h" >> "$dest/PROVENANCE"
echo '@@progress {"phase":"package","message":"Packaging kernel and matching native headers"}'
export THORCH_ROCKNIX_KERNEL_DIR="$dest" THORCH_KERNEL_SOURCE_DIR="$source"
export THORCH_KERNEL_BUILD_DIR="$build" PKGDEST="$work/packages"
for package in linux-thorch linux-thorch-headers; do
  (cd "$work/recipes/$package"; makepkg --nodeps --nocheck --noconfirm)
done
sha256sum "$work"/packages/*.pkg.tar.* > "$work/packages/SHA256SUMS"
echo '@@progress {"phase":"done","message":"Kernel packages built; not installed"}'
