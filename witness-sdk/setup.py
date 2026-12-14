"""Build customization: platform-tagged wheel (ships compiled ELF) + source build of the native engine."""
import os
import subprocess
import sysconfig

from setuptools import setup
from setuptools.dist import Distribution
from setuptools.command.build_py import build_py

try:
    from wheel.bdist_wheel import bdist_wheel
except ImportError:
    bdist_wheel = None


if bdist_wheel is not None:
    class PlatWheel(bdist_wheel):
        def get_tag(self):
            # python-version-independent ctypes binding, platform-specific ELF
            return 'py3', 'none', 'linux_x86_64'



class BinaryDistribution(Distribution):
    def has_ext_modules(self):
        return True


class BuildPy(build_py):
    def run(self):
        # compile the C++ engine from source when a compiler is available;
        # otherwise ship the prebuilt artifact that is already in the package dir.
        here = os.path.dirname(os.path.abspath(__file__))
        src = os.path.join(here, 'native', 'src', 'witness_native.cpp')
        out = os.path.join(here, 'witness', 'libwitness_native.so')
        if os.path.exists(src):
            cc = os.environ.get('CXX', 'c++')
            try:
                subprocess.check_call([
                    cc, '-std=c++20', '-O2', '-shared', '-fPIC',
                    '-o', out, src,
                ])
            except (subprocess.CalledProcessError, FileNotFoundError):
                if not os.path.exists(out):
                    raise RuntimeError('native engine build failed and no prebuilt artifact present')
        super().run()


setup(distclass=BinaryDistribution, cmdclass={'build_py': BuildPy, 'bdist_wheel': PlatWheel})
