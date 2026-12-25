"""Slot bookkeeping in Redis.

agents            hash   child id -> {"addr": "ip:port", "slots": n}
alive:<child>     string heartbeat, expires when the child stops
slot:<child>:<n>  string job id, expires unless the child renews it
job:<job>         hash   {"scam": id, "slot": key}
"""

SLOT_TTL = 30
JOB_TTL = 600

# Picks the live child with the most free slots and takes one slot on it.
CLAIM = """
local agents = redis.call('HGETALL', 'agents')
local best, bestfree, bestaddr, bestkey
for i = 1, #agents, 2 do
  local id = agents[i]
  if redis.call('EXISTS', 'alive:' .. id) == 0 then
    redis.call('HDEL', 'agents', id)
  else
    local info = cjson.decode(agents[i + 1])
    local free, first = 0, nil
    for n = 1, info.slots do
      local key = 'slot:' .. id .. ':' .. n
      if redis.call('EXISTS', key) == 0 then
        free = free + 1
        if not first then first = key end
      end
    end
    if free > 0 and (not best or free > bestfree) then
      best, bestfree, bestaddr, bestkey = id, free, info.addr, first
    end
  end
end
if not best then return false end
redis.call('SET', bestkey, ARGV[1], 'EX', ARGV[2])
return {bestaddr, bestkey}
"""

# Frees a slot only if it is still held by this job.
RELEASE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
"""


async def claim(r, job_id):
    res = await r.eval(CLAIM, 0, job_id, SLOT_TTL)
    return (res[0], res[1]) if res else None


async def release(r, slot_key, job_id):
    await r.eval(RELEASE, 1, slot_key, job_id)
