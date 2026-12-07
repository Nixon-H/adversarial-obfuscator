#!/usr/bin/env python3
"""Resume the full profile matrix when the OpenCode Go DeepSeek lane is healthy."""
import json,os,subprocess,sys,time,socket
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
MATRIX_ID='go-v12'
MODEL='opencode-go/deepseek-v4.1-flash'
STATUS=Path('/home/nixon/absmax-scratch/profile-matrix-opencode-go-watchdog-status.json')
PIDFILE=Path('/home/nixon/absmax-scratch/profile-matrix-opencode-go-watchdog.pid')
LOCK=Path('/home/nixon/absmax-scratch/profile-matrix-opencode-go-watchdog.lock')
RESULTS=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_profile_matrix_go-v12/results'
RUNNER=ROOT/'re-bench/tools/run_profile_matrix.py'
ARCHIVER=ROOT/'re-bench/tools/archive_invalid_matrix_results.py'
PROXY_SOCK='/home/nixon/absmax-tokenharbor-proxy/opencode-go.sock'


def probe():
    try:
        sock=socket.socket(socket.AF_UNIX);sock.settimeout(20);sock.connect(PROXY_SOCK)
        body=json.dumps({'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':'Reply OK'}],'max_tokens':8,'temperature':0},separators=(',',':')).encode()
        req=(b'POST /v1/chat/completions HTTP/1.1\r\nHost: opencode-go.local\r\nContent-Type: application/json\r\nx-opencode-session: absmax-watchdog-probe-v1\r\nContent-Length: '+str(len(body)).encode()+b'\r\nConnection: close\r\n\r\n'+body)
        sock.sendall(req);data=sock.recv(500);sock.close()
        line=data.split(b'\r\n',1)[0].decode(errors='replace')
        return line.startswith('HTTP/') and ' 200' in line,line
    except Exception as e:
        return False,type(e).__name__


def runner_alive():
    live=[]
    try:
        out=subprocess.run(['pgrep','-f','run_profile_matrix.py'],text=True,capture_output=True,timeout=5).stdout.split()
        for x in out:
            try:
                cmd=Path('/proc/'+x+'/cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
            except Exception:
                continue
            if 'run_profile_matrix.py' in cmd and MATRIX_ID in cmd:
                live.append(int(x))
    except Exception:
        pass
    return live


def matrix_complete():
    """LA-1155: a stale or corrupt complete:true used to suppress all
    recovery.  The boolean is cross-checked against its own job
    accounting -- contradictory or absent counters are not trusted."""
    p=Path('/home/nixon/absmax-scratch/profile-matrix-'+MATRIX_ID+'-status.json')
    try:
        st=json.loads(p.read_text())
    except Exception:
        return False
    if not st.get('complete'):
        return False
    planned=st.get('jobs_planned') or 0
    done=st.get('completed') or 0
    if planned and done < planned:
        return False
    if not planned and not done:
        return False
    return True


def start_matrix():
    env=dict(os.environ)
    env['ABSMAX_PROFILE_MATRIX_ID']=MATRIX_ID
    out=open('/home/nixon/absmax-scratch/profile-matrix-'+MATRIX_ID+'-retry.out','ab')
    err=open('/home/nixon/absmax-scratch/profile-matrix-'+MATRIX_ID+'-retry.err','ab')
    subprocess.Popen([sys.executable,str(RUNNER),'--model',MODEL,'--matrix-id',MATRIX_ID,'--attempts','1','--parallel','2'],cwd=str(ROOT),env=env,stdout=out,stderr=err,start_new_session=True)


def main():
    import fcntl
    LOCK.parent.mkdir(parents=True,exist_ok=True)
    fh=open(LOCK,'a+')
    try:
        fcntl.flock(fh.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        return 0
    PIDFILE.write_text(str(os.getpid()))
    deadline=time.time()+12*3600
    while time.time()<deadline:
        ok,line=probe();live=runner_alive();complete=matrix_complete()
        state={'time':time.time(),'model':MODEL,'matrix_id':MATRIX_ID,'opencode_go_probe_ok':ok,'opencode_go_probe_status':line,'runner_pids':live,'matrix_complete':complete}
        STATUS.write_text(json.dumps(state,indent=2))
        if complete:
            return 0
        if ok and not live:
            subprocess.run([sys.executable,str(ARCHIVER),'--results-dir',str(RESULTS),'--provider-only'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
            start_matrix()
        time.sleep(180)
    return 2

if __name__=='__main__':
    raise SystemExit(main())
