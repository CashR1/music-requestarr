"""Copy and publish audio safely on POSIX and ACL-restricted datasets.

Only a denied chmod on the NEW file is tolerated. Real I/O errors, permissions
required to create/write/replace, and broader group/other mode bits still fail.
"""
import errno, os, shutil, stat
try:import fcntl
except ImportError:fcntl=None
from pathlib import Path

ACL_DENIED={errno.EPERM,errno.EACCES}
IGNORABLE_XATTR={errno.EPERM,errno.EACCES,errno.ENOTSUP,errno.ENODATA,errno.EINVAL}

class OperationError(OSError):
    def __init__(self, stage, cause):
        self.stage=stage
        self.errno=getattr(cause,'errno',None)
        self.permission=self.errno in ACL_DENIED or self.errno==errno.EROFS
        super().__init__(f"{'Filesystem permission denied' if self.permission else 'Filesystem error'} during {stage}: {getattr(cause,'strerror',None) or cause}. Check the dataset ACL and mount access.")

def operation(stage,fn,*args,**kw):
    try:return fn(*args,**kw)
    except OSError as e:raise OperationError(stage,e) from e

def permission_error(e):
    return isinstance(e,OperationError) and e.permission or isinstance(e,PermissionError) or isinstance(e,OSError) and e.errno in (errno.EPERM,errno.EACCES,errno.EROFS)

def copy_attrs(src,dst,source_stat):
    # Like copy2, retain timestamps and readable/copiable extended attributes.
    # Never request a privilege, ownership change or force a restricted ACL.
    operation('preserving temporary file timestamps',os.utime,dst,ns=(source_stat.st_atime_ns,source_stat.st_mtime_ns),follow_symlinks=False)
    omitted=[]
    if hasattr(os,'listxattr'):
        try:names=os.listxattr(src,follow_symlinks=False)
        except OSError as e:
            if e.errno not in IGNORABLE_XATTR:raise OperationError('reading source attributes',e) from e
            names=[];omitted.append('source extended attributes unavailable')
        for name in names:
            # Never propagate executable privilege bits/capabilities to audio.
            if name=='security.capability':continue
            try:os.setxattr(dst,name,os.getxattr(src,name,follow_symlinks=False),follow_symlinks=False)
            except OSError as e:
                if e.errno not in IGNORABLE_XATTR:raise OperationError('preserving temporary file attributes',e) from e
                omitted.append('extended attribute not preserved')
    desired=stat.S_IMODE(source_stat.st_mode)&0o777
    actual=stat.S_IMODE(operation('checking temporary file permissions',os.stat,dst,follow_symlinks=False).st_mode)&0o777
    inherited=False
    # Avoid gratuitous chmod, which is denied for non-trivial TrueNAS ACLs.
    if actual!=desired:
        try:os.chmod(dst,desired,follow_symlinks=False)
        except OSError as e:
            if e.errno not in ACL_DENIED:raise OperationError('setting temporary file permissions',e) from e
            inherited=True
    new=operation('checking temporary file permissions',os.stat,dst,follow_symlinks=False)
    actual=stat.S_IMODE(new.st_mode)&0o777
    if inherited and actual&0o077&~desired:
        raise OperationError('preserving access (replacement has broader group/other mode bits)',PermissionError(errno.EPERM,'Refusing to broaden file permissions'))
    return {'acl_compatible':inherited,'source_mode':oct(desired),'replacement_mode':oct(actual),
            'ownership_changed':(source_stat.st_uid,source_stat.st_gid)!=(new.st_uid,new.st_gid),
            'attributes_omitted':len(omitted),
            'warning':('chmod restricted; retained the new file ACL and permitted attributes. Verify other services can access the replacement.' if inherited else '')}

def clone_or_copy(original,target):
    """Try independent copy-on-write extents, never hardlinks. Unsupported filesystems fall back."""
    if fcntl is not None:
        try:
            fcntl.ioctl(target.fileno(),0x40049409,original.fileno()) # Linux FICLONE
            return 'reflink'
        except OSError as e:
            if e.errno not in (errno.EOPNOTSUPP,errno.ENOTTY,errno.EXDEV,errno.EINVAL,errno.EPERM,errno.EACCES,errno.ENOSYS):raise
            target.seek(0);target.truncate(0);original.seek(0)
    shutil.copyfileobj(original,target,1024*1024)
    return 'stream copy'

def copy_file(src,dst,*,private=False):
    """Exclusive destination; return permission diagnostics. Private copies only contain bytes."""
    src=Path(src);dst=Path(dst);created=False
    st=operation('reading source file information',src.stat)
    try:
        with operation('opening source file',src.open,'rb') as original:
            flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)
            # Request the original access bits on creation; keep the process umask.
            # A temporary audio copy must be writable by the repair process.
            fd=operation('creating temporary file',os.open,dst,flags,0o600 if private else (stat.S_IMODE(st.st_mode)&0o777)|0o600)
            created=True
            with os.fdopen(fd,'wb') as target:
                method=operation('copying file contents',clone_or_copy,original,target)
                operation('flushing temporary file',target.flush)
        return {} if private else copy_attrs(src,dst,st)|{'copy_method':method}
    except BaseException:
        if created:
            try:dst.unlink(missing_ok=True)
            except OSError:pass
        raise

def check_parent(path):
    # Actual create/write/replace still enforce filesystem permissions.
    if not os.access(path.parent,os.W_OK|os.X_OK):
        raise OperationError('accessing the release folder',PermissionError(errno.EACCES,'Write/traverse access is unavailable'))

def replacement_info(source, target):
    st=source.stat();new=target.stat()
    old=stat.S_IMODE(st.st_mode)&0o777;actual=stat.S_IMODE(new.st_mode)&0o777
    return {'source_mode':oct(old),'replacement_mode':oct(actual),'ownership_changed':(st.st_uid,st.st_gid)!=(new.st_uid,new.st_gid)}
