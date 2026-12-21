#include <jni.h>
#include <vulkan/vulkan.h>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include <algorithm>
#include <thread>
#include <sstream>
using Clock=std::chrono::steady_clock;
static std::string cpu(){
    volatile uint64_t v=0x42; constexpr uint64_t iterations=8000000;
    auto begin=Clock::now();
    for(uint64_t i=0;i<iterations;i++)v=(v^(v>>17))*0x9e3779b97f4a7c15ULL+i;
    double ms=std::chrono::duration<double,std::milli>(Clock::now()-begin).count();
    std::ostringstream o;o<<"{\"test\":\"native_cpu_integer\",\"ms\":"<<ms<<",\"iterations\":"<<iterations<<",\"checksum\":\""<<v<<"\"}";return o.str();
}
static std::string gpu(){
    VkInstance instance=VK_NULL_HANDLE;VkDevice dev=VK_NULL_HANDLE;VkBuffer buffer=VK_NULL_HANDLE;
    VkDeviceMemory memory=VK_NULL_HANDLE;VkCommandPool pool=VK_NULL_HANDLE;VkQueryPool queries=VK_NULL_HANDLE;VkFence fence=VK_NULL_HANDLE;
    auto cleanup=[&](){if(dev){vkDeviceWaitIdle(dev);if(fence)vkDestroyFence(dev,fence,nullptr);if(queries)vkDestroyQueryPool(dev,queries,nullptr);if(pool)vkDestroyCommandPool(dev,pool,nullptr);if(buffer)vkDestroyBuffer(dev,buffer,nullptr);if(memory)vkFreeMemory(dev,memory,nullptr);vkDestroyDevice(dev,nullptr);}if(instance)vkDestroyInstance(instance,nullptr);};
    auto fail=[&](const char* message){cleanup();return std::string("{\"error\":\"")+message+"\"}";};
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};app.pApplicationName="AgentDesk Lab";app.apiVersion=VK_API_VERSION_1_0;
    VkInstanceCreateInfo ic{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};ic.pApplicationInfo=&app;
    if(vkCreateInstance(&ic,nullptr,&instance)!=VK_SUCCESS)return fail("Vulkan instance unavailable");
    uint32_t count=0;if(vkEnumeratePhysicalDevices(instance,&count,nullptr)!=VK_SUCCESS||!count)return fail("No Vulkan device");
    std::vector<VkPhysicalDevice> ds(count);if(vkEnumeratePhysicalDevices(instance,&count,ds.data())!=VK_SUCCESS)return fail("Vulkan enumeration failed");
    VkPhysicalDevice physical=VK_NULL_HANDLE;uint32_t qi=0,bits=0;
    for(auto d:ds){uint32_t n=0;vkGetPhysicalDeviceQueueFamilyProperties(d,&n,nullptr);std::vector<VkQueueFamilyProperties> q(n);vkGetPhysicalDeviceQueueFamilyProperties(d,&n,q.data());
        for(uint32_t i=0;i<n;i++)if(q[i].queueCount&&(q[i].queueFlags&VK_QUEUE_GRAPHICS_BIT)&&q[i].timestampValidBits){physical=d;qi=i;bits=q[i].timestampValidBits;break;}if(physical)break;}
    if(!physical)return fail("GPU timestamps unavailable");
    VkPhysicalDeviceProperties props{};vkGetPhysicalDeviceProperties(physical,&props);
    float priority=1;VkDeviceQueueCreateInfo qc{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};qc.queueFamilyIndex=qi;qc.queueCount=1;qc.pQueuePriorities=&priority;
    VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};dc.queueCreateInfoCount=1;dc.pQueueCreateInfos=&qc;
    if(vkCreateDevice(physical,&dc,nullptr,&dev)!=VK_SUCCESS)return fail("Vulkan device creation failed");
    VkQueue queue;vkGetDeviceQueue(dev,qi,0,&queue);
    constexpr VkDeviceSize bytes=16*1024*1024;constexpr uint32_t repeats=32;
    VkBufferCreateInfo bc{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};bc.size=bytes;bc.usage=VK_BUFFER_USAGE_TRANSFER_DST_BIT;bc.sharingMode=VK_SHARING_MODE_EXCLUSIVE;
    if(vkCreateBuffer(dev,&bc,nullptr,&buffer)!=VK_SUCCESS)return fail("Vulkan buffer failed");
    VkMemoryRequirements req{};vkGetBufferMemoryRequirements(dev,buffer,&req);VkPhysicalDeviceMemoryProperties mp{};vkGetPhysicalDeviceMemoryProperties(physical,&mp);
    uint32_t mt=UINT32_MAX;for(uint32_t i=0;i<mp.memoryTypeCount;i++)if((req.memoryTypeBits&(1u<<i))&&(mp.memoryTypes[i].propertyFlags&VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)){mt=i;break;}
    if(mt==UINT32_MAX)return fail("No device-local memory");
    VkMemoryAllocateInfo ma{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ma.allocationSize=req.size;ma.memoryTypeIndex=mt;
    if(vkAllocateMemory(dev,&ma,nullptr,&memory)!=VK_SUCCESS||vkBindBufferMemory(dev,buffer,memory,0)!=VK_SUCCESS)return fail("Vulkan memory allocation failed");
    VkCommandPoolCreateInfo pc{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};pc.queueFamilyIndex=qi;
    if(vkCreateCommandPool(dev,&pc,nullptr,&pool)!=VK_SUCCESS)return fail("Vulkan pool failed");
    VkCommandBufferAllocateInfo ca{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};ca.commandPool=pool;ca.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY;ca.commandBufferCount=1;
    VkCommandBuffer cmd;if(vkAllocateCommandBuffers(dev,&ca,&cmd)!=VK_SUCCESS)return fail("Vulkan commands failed");
    VkQueryPoolCreateInfo qp{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};qp.queryType=VK_QUERY_TYPE_TIMESTAMP;qp.queryCount=2;
    if(vkCreateQueryPool(dev,&qp,nullptr,&queries)!=VK_SUCCESS)return fail("Vulkan timestamp pool failed");
    VkFenceCreateInfo fc{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};if(vkCreateFence(dev,&fc,nullptr,&fence)!=VK_SUCCESS)return fail("Vulkan fence failed");
    VkCommandBufferBeginInfo cb{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};if(vkBeginCommandBuffer(cmd,&cb)!=VK_SUCCESS)return fail("Vulkan command begin failed");
    vkCmdResetQueryPool(cmd,queries,0,2);vkCmdWriteTimestamp(cmd,VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,queries,0);
    for(uint32_t i=0;i<repeats;i++){
        vkCmdFillBuffer(cmd,buffer,0,bytes,i);
        VkMemoryBarrier barrier{VK_STRUCTURE_TYPE_MEMORY_BARRIER};barrier.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;barrier.dstAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;
        vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,1,&barrier,0,nullptr,0,nullptr);
    }
    vkCmdWriteTimestamp(cmd,VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT,queries,1);
    if(vkEndCommandBuffer(cmd)!=VK_SUCCESS)return fail("Vulkan command end failed");
    VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};si.commandBufferCount=1;si.pCommandBuffers=&cmd;
    if(vkQueueSubmit(queue,1,&si,fence)!=VK_SUCCESS||vkWaitForFences(dev,1,&fence,VK_TRUE,10000000000ULL)!=VK_SUCCESS)return fail("GPU submission failed");
    uint64_t ts[2]={};if(vkGetQueryPoolResults(dev,queries,0,2,sizeof(ts),ts,sizeof(uint64_t),VK_QUERY_RESULT_64_BIT|VK_QUERY_RESULT_WAIT_BIT)!=VK_SUCCESS)return fail("GPU timestamp read failed");
    uint64_t ticks=ts[1]-ts[0];if(bits<64)ticks&=((1ULL<<bits)-1);
    double ms=double(ticks)*props.limits.timestampPeriod/1e6;
    if(ms<=0)return fail("Invalid GPU duration");
    std::ostringstream o;o<<"{\"test\":\"vulkan_fill_timestamp\",\"ms\":"<<ms<<",\"bytes\":"<<(bytes*repeats)<<",\"vendor\":"<<props.vendorID<<",\"device\":"<<props.deviceID<<",\"driver\":"<<props.driverVersion<<"}";
    cleanup();return o.str();
}
extern "C" JNIEXPORT jstring JNICALL Java_com_agentdesk_mobile_HardwareLab_nativeRun(JNIEnv* env,jclass,jstring name){
    const char* n=env->GetStringUTFChars(name,nullptr);std::string kind(n);env->ReleaseStringUTFChars(name,n);
    std::string result=kind=="cpu"?cpu():kind=="gpu"?gpu():"{\"error\":\"Unknown benchmark\"}";
    return env->NewStringUTF(result.c_str());
}
