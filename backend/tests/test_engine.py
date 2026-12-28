from app.engine import risk,level,route,valid,Engine

def test_risk():
 assert risk(0,0,0,0,0)==0
 assert risk(20,1,1,1,1)==100
 assert level(75)=='Critical'

def test_route():
 p=route((16,8),(31,5),{})
 assert p and p[-1]==(31,5)
 assert all(valid(x+.01,y+.01) for x,y in p)

def test_reset():
 e=Engine()
 e.running=True
 e.tick()
 assert e.t>0
 e.reset()
 assert e.t==0 and not e.running and len(e.agents)==100
 e.db.close()
