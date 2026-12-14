"""Build customization: platform-tagged wheel (ships compiled ELF) + source build of the native engine."""
import os
import subprocess
import sysconfig

from setuptools import setup, find_packages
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
            return 'py3', 'none', sysconfig.get_platform().replace('-', '_')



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


setup(
    name='witness-graph-sdk',
    version='0.1.0',
    description='Graph retrieval and incremental answer repair SDK over SelfGraph/HydraDB',
    long_description=open(os.path.join(os.path.dirname(__file__), 'README.md'), encoding='utf8').read(),
    long_description_content_type='text/markdown',
    license='Apache-2.0',
    packages=find_packages(include=['witness', 'witness.*']),
    package_data={'witness': ['libwitness_native.so']},
    python_requires='>=3.10',
    install_requires=['selfgraph>=0.3.0', 'pydantic>=2', 'neo4j>=5'],
    distclass=BinaryDistribution,
    cmdclass={'build_py': BuildPy, 'bdist_wheel': PlatWheel},
)
