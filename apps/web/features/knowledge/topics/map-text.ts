// Reviewed map IDs paired with apps/backend/app/data/topic_catalog.json.
// Only display text is shared. Never infer identity, counts or follows from a name.
type Copy = readonly [nameZh: string, nameEn: string, descriptionZh: string, descriptionEn?: string];
const copy: Partial<Record<string, Copy>> = {
  // semi-supervised-learning
  "sz:topic:73f3fdf4a385": ["半监督学习","Semi-Supervised Learning","一种同时利用少量标注数据与大量未标注数据进行训练的机器学习方法。","A machine learning method that trains using both a small amount of labeled data and a large amount of unlabeled data."],
  // active-learning
  "sz:topic:8f8a2da9d780": ["主动学习","Active Learning","一种由模型主动选择最有价值的未标注样本进行标注以降低标注成本的机器学习方法。","A machine learning method in which the model actively selects the most valuable unlabeled samples for annotation to reduce labeling cost."],
  // supervised-fine-tuning
  "sz:topic:bdd4907e63c3": ["监督微调","Supervised Fine-Tuning","一种使用高质量标注数据对预训练大语言模型进行微调的对齐方法。","An alignment method that fine-tunes a pre-trained large language model using high-quality labeled data."],
  // unsupervised-learning
  "sz:topic:ac3d63ad1a88": ["无监督学习","Unsupervised Learning","一种在无标注数据上发现内在结构与模式的机器学习方法。","A machine learning method that discovers intrinsic structures and patterns from unlabeled data."],
  // sparse-autoencoders
  "merged:topic:46cae4a0bdf9": ["稀疏自编码器","Sparse Autoencoders","一种通过稀疏约束学习可解释特征表示的无监督神经网络模型。","An unsupervised neural network model that learns interpretable feature representations through sparsity constraints."],
  // self-supervised-learning
  "sz:topic:ae2960c0b15f": ["自监督学习","Self-Supervised Learning","一种利用数据自身构造监督信号进行表征学习的机器学习方法。","A machine learning method that constructs supervisory signals from the data itself for representation learning."],
  // representation-learning
  "sz:topic:ea78c6218864": ["表征学习","Representation Learning","一种从原始数据中自动学习有效特征表示的机器学习方法。","A machine learning method that automatically learns effective feature representations from raw data."],
  // contrastive-learning
  "sz:topic:b3b95c099456": ["对比学习","Contrastive Learning","一种通过拉近相似样本、推远不相似样本来学习表征的机器学习方法。","A machine learning method that learns representations by pulling similar samples closer and pushing dissimilar samples apart."],
  // information-bottleneck
  "merged:topic:3ceb204376cb": ["信息瓶颈","Information Bottleneck","一种在保留相关信息的同时压缩输入表示的信息论方法。","An information-theoretic method that compresses input representations while preserving relevant information."],
  // autoencoder
  "merged:topic:34aab13a51ce": ["自编码器","Autoencoder","一种通过编码器-解码器架构学习数据压缩表示并重建输入的神经网络模型。","A neural network model that learns compressed representations of data and reconstructs inputs through an encoder-decoder architecture."],
  // transfer-learning
  "sz:topic:148e575dbb95": ["迁移学习","Transfer Learning","一种将从源任务中学到的知识迁移应用到目标任务的机器学习方法。","A machine learning method that transfers knowledge learned from a source task to a target task."],
  // zero-shot-learning
  "sz:topic:e0049897e310": ["零样本学习","Zero-Shot Learning","一种大语言模型在无任务示例的情况下仅通过指令描述完成新任务的能力。","An ability of large language models to perform new tasks from instruction descriptions alone without task examples."],
  // test-time-adaptation
  "sz:topic:b8e660724256": ["测试时适应","Test-Time Adaptation","一种在推理阶段根据测试输入动态调整模型以应对分布变化的方法。","A method that dynamically adjusts the model during inference based on test inputs to handle distribution shifts."],
  // parameter-efficient-fine-tuning
  "sz:topic:03e3635bc07b": ["参数高效微调","Parameter-Efficient Fine-Tuning","一种仅更新少量参数即可使预训练大模型适配下游任务的微调方法。","A fine-tuning method that adapts a pre-trained large model to downstream tasks by updating only a small number of parameters."],
  // cross-lingual-transfer
  "nlp:C010": ["跨语言迁移","Cross-Lingual Transfer","一种将从高资源语言学到的知识迁移到低资源语言的方法。","A method that transfers knowledge learned from high-resource languages to low-resource languages."],
  // continual-learning
  "sz:topic:d59fba020291": ["持续学习","Continual Learning","一种使模型在连续到来的任务流中不断学习且不遗忘旧知识的机器学习方法。","A machine learning method that enables a model to learn continuously from a stream of tasks without forgetting previous knowledge."],
  // deep-learning
  "sz:topic:9bea2bda7ac5": ["深度学习","Deep Learning","一种基于多层神经网络自动学习层次化特征表示的机器学习方法。","A machine learning method that learns hierarchical feature representations through multi-layer neural networks."],
  // transformer
  "sz:topic:7151470ffb99": ["Transformer","Transformer","一种基于自注意力机制的并行化序列建模神经网络架构。","A parallelized sequence modeling neural network architecture based on the self-attention mechanism."],
  // vision-transformer
  "sz:topic:0ff760d534c5": ["视觉Transformer","Vision Transformer","一种将图像划分为补丁序列并利用Transformer架构进行特征提取的神经网络模型。","A neural network model that divides an image into a sequence of patches and extracts features using the Transformer architecture."],
  // diffusion-transformer
  "merged:topic:3412fdc851e9": ["扩散Transformer","Diffusion Transformer","一种将Transformer架构用于扩散模型去噪网络的生成模型。","A generative model that uses the Transformer architecture as the denoising network in a diffusion model."],
  // graph-neural-networks
  "sz:topic:43a0ee28e69e": ["图神经网络","Graph Neural Networks","一种直接在图结构数据上进行消息传递与特征聚合的神经网络模型。","A neural network model that performs message passing and feature aggregation directly on graph-structured data."],
  // model-merging
  "sz:topic:400a8e075ff7": ["模型合并","Model Merging","一种将多个独立训练的模型参数直接合并为一个模型的方法。","A method that directly combines the parameters of multiple independently trained models into a single model."],
  // attention-mechanism
  "sz:topic:db9d8ea03532": ["注意力机制","Attention Mechanism","一种使模型在处理序列时动态关注相关位置信息的神经网络机制。","A neural network mechanism that enables a model to dynamically focus on relevant positions when processing sequences."],
  // diffusion-models
  "sz:topic:dff51337d5f8": ["扩散模型","Diffusion Models","一种通过逐步去噪从随机噪声中生成高质量数据的生成模型。","A generative model that generates high-quality data from random noise through iterative denoising."],
  // vae
  "sz:topic:48e1c943f8b4": ["变分自编码器","Variational Autoencoder","一种基于变分推断学习数据隐变量表示的生成模型。","A generative model that learns latent variable representations of data based on variational inference."],
  // normalizing-flows
  "sz:topic:8ab51018c6b3": ["归一化流","Normalizing Flows","一种通过可逆变换将简单分布映射为复杂数据分布的生成模型。","A generative model that maps a simple distribution to a complex data distribution through invertible transformations."],
  // deep-reinforcement-learning
  "merged:topic:489425f6dfbe": ["深度强化学习","Deep Reinforcement Learning","一种将深度神经网络与强化学习结合以解决高维决策问题的机器学习方法。","A machine learning method that combines deep neural networks with reinforcement learning to solve high-dimensional decision problems."],
  // generative-models
  "sz:topic:e2ebc59779f0": ["生成模型","Generative Models","一类学习数据分布并能够生成新样本的机器学习模型。","A class of machine learning models that learn data distributions and can generate new samples."],
  // flow-matching
  "sz:topic:a705f33415ec": ["流匹配","Flow Matching","一种通过学习概率流路径上的向量场来生成数据的生成模型方法。","A generative model method that generates data by learning vector fields along probability flow paths."],
  // optimal-transport
  "merged:topic:4c87c284b3e0": ["最优传输","Optimal Transport","一种研究如何以最小代价将一个概率分布变换为另一个概率分布的数学方法。","A mathematical method that studies how to transform one probability distribution into another with minimal cost."],
  // automl
  "sz:topic:bbd4cdcc6de3": ["自动机器学习","Automated Machine Learning","一种自动完成模型选择、超参数调优与特征工程的机器学习方法。","A machine learning method that automates model selection, hyperparameter tuning, and feature engineering."],
  // federated-learning
  "sz:topic:bc43be7de9fb": ["联邦学习","Federated Learning","一种在不共享原始数据的前提下多方协同训练模型的机器学习方法。","A machine learning method that enables multiple parties to collaboratively train a model without sharing raw data."],
  // causal-inference
  "merged:topic:0a82c33982b9": ["因果推断","Causal Inference","一种从观测或实验数据中推断变量间因果关系的统计方法。","A statistical method that infers causal relationships between variables from observational or experimental data."],
  // online-learning
  "sz:topic:a60caac6a6a4": ["在线学习","Online Learning","一种在数据逐到来时实时更新模型参数的机器学习方法。","A machine learning method that updates model parameters in real time as data arrives sequentially."],
  // policy-gradient
  "sz:topic:6d20354eac6a": ["策略梯度","Policy Gradient","一种通过计算回报对策略参数的梯度来更新策略的强化学习方法。","A reinforcement learning method that updates the policy by computing the gradient of return with respect to policy parameters."],
  // policy-optimization
  "merged:topic:88dfa258cfa1": ["策略优化","Policy Optimization","一种通过直接优化参数化策略来最大化期望回报的强化学习方法。","A reinforcement learning method that directly optimizes a parameterized policy to maximize expected return."],
  // offline-reinforcement-learning
  "merged:topic:d42f0d3fa822": ["离线强化学习","Offline Reinforcement Learning","一种仅利用预先采集的固定数据集进行策略学习而无需与环境交互的强化学习方法。","A reinforcement learning method that learns policies solely from a pre-collected fixed dataset without interacting with the environment."],
  // multi-agent-reinforcement-learning
  "merged:topic:c8dd389cdb34": ["多智能体强化学习","Multi-Agent Reinforcement Learning","一种多个智能体在共享环境中通过强化学习协同学习策略的方法。","A method in which multiple agents collaboratively learn policies through reinforcement learning in a shared environment."],
  // planning
  "sz:topic:c04a74e5c9dd": ["任务规划","Task Planning","一种将复杂目标分解为可执行步骤序列的智能体决策方法。","An agent decision-making method that decomposes complex goals into sequences of executable steps."],
  // monte-carlo-tree-search
  "sz:topic:95e4b7ca60ed": ["蒙特卡洛树搜索","Monte Carlo Tree Search","一种通过随机采样与树搜索结合来寻找最优决策的搜索方法。","A search method that combines random sampling with tree search to find optimal decisions."],
  // image-classification
  "sz:topic:81c01149697e": ["图像分类","Image Classification","一种将输入图像分配到预定义类别中的计算机视觉方法。","A computer vision method that assigns an input image to one of predefined categories."],
  // object-detection
  "sz:topic:ac357220132f": ["目标检测","Object Detection","一种在图像中定位并识别特定类别物体的计算机视觉方法。","A computer vision method that locates and identifies objects of specific categories in an image."],
  // 3d-object-detection
  "cv:C002": ["三维目标检测","3D Object Detection","一种在三维空间中定位并识别物体的计算机视觉方法。","A computer vision method that locates and identifies objects in 3D space."],
  // semantic-segmentation
  "review:cv:semantic_segmentation": ["语义分割","Semantic Segmentation","一种对图像中每个像素进行类别标注的计算机视觉方法。","A computer vision method that assigns a category label to every pixel in an image."],
  // medical-image-segmentation
  "cso35:2ce002e796c0520b": ["医学图像分割","Medical Image Segmentation","一种对医学影像中器官或病灶区域进行像素级分割的方法。","A method that performs pixel-level segmentation of organs or lesion regions in medical images."],
  // 3d-reconstruction
  "cv:C006": ["三维重建","3D Reconstruction","一种从二维图像或传感器数据恢复物体三维几何结构的计算机视觉方法。","A computer vision method that recovers the 3D geometric structure of objects from 2D images or sensor data."],
  // novel-view-synthesis
  "sz:topic:e8592251a7f1": ["新视角合成","Novel View Synthesis","一种从已知视角图像生成未观测视角图像的计算机视觉方法。","A computer vision method that generates images from unobserved viewpoints based on images from known viewpoints."],
  // nerf
  "merged:topic:382df399aed0": ["神经辐射场","Neural Radiance Fields","一种用多层感知机隐式表示场景辐射场并实现新视角合成的方法。","A method that implicitly represents a scene's radiance field with a multilayer perceptron for novel view synthesis."],
  // 3d-generation
  "sz:topic:826cf65ce85f": ["三维生成","3D Generation","一种根据文本或图像自动生成三维物体或场景的生成式AI方法。","A generative AI method that automatically generates 3D objects or scenes from text or images."],
  // video-understanding
  "sz:topic:2c7cdc65109a": ["视频理解","Video Understanding","一种对视频内容进行语义分析与事件理解的计算机视觉方法。","A computer vision method that performs semantic analysis and event understanding of video content."],
  // action-recognition
  "cv:C007": ["动作识别","Action Recognition","一种从视频序列中识别并分类人体动作的计算机视觉方法。","A computer vision method that recognizes and classifies human actions from video sequences."],
  // video-question-answering
  "review:cv:video_qa": ["视频问答","Video Question Answering","一种根据视频内容回答自然语言问题的多模态方法。","A multimodal method that answers natural language questions based on video content."],
  // long-video-understanding
  "review:v5:cv_krr_trust:long_video_understanding": ["长视频理解","Long Video Understanding","一种对时长较长的视频进行全局语义分析与事件理解的方法。","A method that performs global semantic analysis and event understanding of long-duration videos."],
  // image-restoration
  "cv:C008": ["图像复原","Image Restoration","一种从退化图像中恢复清晰原始图像的计算机视觉方法。","A computer vision method that recovers a clear original image from a degraded image."],
  // image-quality-assessment
  "review:cv:image_quality": ["图像质量评价","Image Quality Assessment","一种自动度量图像感知质量的计算机视觉方法。","A computer vision method that automatically measures the perceptual quality of images."],
  // image-generation
  "sz:topic:481acc2c1413": ["图像生成","Image Generation","一种自动生成符合特定条件或风格的新图像的生成式AI方法。","A generative AI method that automatically generates new images conforming to specific conditions or styles."],
  // video-generation
  "sz:topic:89174fe72eee": ["视频生成","Video Generation","一种根据文本或图像自动生成连续视频序列的生成式AI方法。","A generative AI method that automatically generates continuous video sequences from text or images."],
  // video-diffusion-models
  "merged:topic:814690c9dff7": ["视频扩散模型","Video Diffusion Models","一种基于扩散模型生成高质量视频序列的生成模型。","A generative model based on diffusion models for generating high-quality video sequences."],
  // text-to-image-generation
  "sz:topic:601bf3e49a18": ["文本生成图像","Text-to-Image Generation","一种根据自然语言描述自动生成对应图像的生成式AI方法。","A generative AI method that automatically generates corresponding images from natural language descriptions."],
  // image-editing
  "review:cv:image_editing": ["图像编辑","Image Editing","一种根据文本指令或局部修改对图像进行编辑的生成式AI方法。","A generative AI method that edits images based on text instructions or local modifications."],
  // neural-rendering
  "merged:topic:bd0a930599de": ["神经渲染","Neural Rendering","一种利用神经网络从场景表示生成新视角图像的渲染方法。","A rendering method that generates novel-view images from scene representations using neural networks."],
  // visual-reasoning
  "sz:topic:4df91b0adb49": ["视觉推理","Visual Reasoning","一种基于视觉信息进行逻辑推断与关系推理的计算机视觉方法。","A computer vision method that performs logical inference and relational reasoning based on visual information."],
  // language-models
  "sz:topic:dfb62ce6a43b": ["语言模型","Language Models","一种对自然语言序列的概率分布进行建模的深度学习模型。","A deep learning model that models the probability distribution of natural language sequences."],
  // diffusion-language-models
  "sz:topic:4252cc5e1488": ["扩散语言模型","Diffusion Language Models","一种将扩散过程应用于离散文本生成的语言模型。","A language model that applies the diffusion process to discrete text generation."],
  // extraction
  "sz:topic:a85466c131fc": ["信息抽取","Information Extraction","一种从非结构化文本中自动提取结构化信息的自然语言处理方法。","A natural language processing method that automatically extracts structured information from unstructured text."],
  // ner
  "nlp:C002": ["命名实体识别","Named Entity Recognition","一种从文本中自动识别并分类人名、地名、机构名等实体的方法。","A method that automatically identifies and classifies entities such as person names, locations, and organizations in text."],
  // machine-translation
  "sz:topic:b06f4948ac04": ["机器翻译","Machine Translation","一种利用计算机自动将一种自然语言翻译为另一种自然语言的方法。","A method that automatically translates one natural language into another using a computer."],
  // nmt
  "review:nlp:022": ["神经机器翻译","Neural Machine Translation","一种基于端到端神经网络的机器翻译方法。","A machine translation method based on end-to-end neural networks."],
  // long-form-generation
  "review:v5:nlp:long_text_generation": ["长文本生成","Long-Form Generation","一种生成篇幅较长、结构连贯的自然语言文本的方法。","A method that generates long, structurally coherent natural language text."],
  // multi-hop-question-answering
  "review:nlp:034": ["多跳问答","Multi-Hop Question Answering","一种需要从多个文档或证据中逐步推理才能回答问题的问答方法。","A question answering method that requires step-by-step reasoning across multiple documents or pieces of evidence."],
  // visual-question-answering
  "pilot:I005": ["视觉问答","Visual Question Answering","一种根据图像内容回答自然语言问题的多模态方法。","A multimodal method that answers natural language questions based on image content."],
  // dialogue
  "sz:topic:d5a281931652": ["对话系统","Dialogue Systems","一种使计算机能够与人类进行自然语言对话交互的系统。","A system that enables computers to interact with humans through natural language dialogue."],
  // transliteration
  "review:v15:remaining:transliteration": ["音译","Transliteration","一种将一种文字系统中的字符转换为另一种文字系统对应字符的方法。","A method that converts characters from one writing system to corresponding characters in another writing system."],
  // conversion
  "review:v5:audio:voice_conversion": ["语音转换","Voice Conversion","一种将说话人的语音特征转换为另一说话人风格同时保留语义内容的技术。","A technology that converts a speaker's voice features to another speaker's style while preserving semantic content."],
  // separation
  "review:audio:027": ["语音分离","Speech Separation","一种从混合音频中分离出不同说话人或声源语音信号的方法。","A method that separates speech signals of different speakers or sound sources from mixed audio."],
  // knowledge-graph
  "sz:topic:60dd357bbdf2": ["知识图谱","Knowledge Graph","一种以实体为节点、关系为边结构化表示事实知识的图数据模型。","A graph data model that represents factual knowledge in a structured manner with entities as nodes and relations as edges."],
  // spatial-reasoning
  "merged:topic:563ab39992c2": ["空间推理","Spatial Reasoning","一种使大语言模型具备空间关系理解与几何推理能力的方法。","A method that equips large language models with spatial relationship understanding and geometric reasoning abilities."],
  // cross-modal-alignment
  "sz:topic:429e567ba6bd": ["跨模态对齐","Cross-Modal Alignment","一种学习不同模态数据之间语义对应关系的多模态方法。","A multimodal method that learns semantic correspondences between data from different modalities."],
  // multimodal-fusion
  "sz:topic:c31dd002ca1b": ["多模态融合","Multimodal Fusion","一种将来自不同模态的特征进行整合以提升任务性能的多模态方法。","A multimodal method that integrates features from different modalities to improve task performance."],
  // vision-language-models
  "sz:topic:f2baeaaf73e3": ["视觉语言模型","Vision-Language Models","一种同时处理图像与文本并学习跨模态对齐表示的深度学习模型。","A deep learning model that processes both images and text and learns cross-modal aligned representations."],
  // unified-multimodal-models
  "sz:topic:c17577663fdd": ["统一多模态模型","Unified Multimodal Models","一种用单一模型架构同时处理多种模态理解与生成任务的模型。","A model that uses a single architecture to simultaneously handle understanding and generation tasks across multiple modalities."],
  // multimodal-reasoning
  "sz:topic:fd3c354ec026": ["多模态推理","Multimodal Reasoning","一种融合多种模态信息进行逻辑推理与问题求解的方法。","A method that fuses information from multiple modalities for logical reasoning and problem-solving."],
  // text-to-video-generation
  "pilot:I012": ["文本生成视频","Text-to-Video Generation","一种根据自然语言描述自动生成对应视频的生成式AI方法。","A generative AI method that automatically generates corresponding videos from natural language descriptions."],
  // dense-retrieval
  "merged:topic:b4d44fba9548": ["稠密检索","Dense Retrieval","一种将查询与文档编码为稠密向量并按相似度检索的方法。","A retrieval method that encodes queries and documents as dense vectors and retrieves by similarity."],
  // retrieval-augmented-generation
  "sz:topic:47beed6e49e0": ["检索增强生成","Retrieval-Augmented Generation","一种在生成回答前先从外部知识库检索相关文档并结合上下文的大语言模型方法。","A large language model method that retrieves relevant documents from an external knowledge base before generating answers."],
  // cross-modal-retrieval
  "sz:topic:ebc299f92a0b": ["跨模态检索","Cross-Modal Retrieval","一种用一种模态的查询检索另一种模态相关数据的检索方法。","A retrieval method that uses a query from one modality to retrieve relevant data from another modality."],
  // recommender-systems
  "sz:topic:7177bc630f28": ["推荐系统","Recommender Systems","一种根据用户偏好与历史行为推荐相关物品的信息过滤系统。","An information filtering system that recommends relevant items based on user preferences and historical behavior."],
  // sequential-recommendation
  "review:cloud:a57f57679ef9": ["序列推荐","Sequential Recommendation","一种根据用户历史交互序列预测下一个感兴趣物品的推荐方法。","A recommendation method that predicts the next item of interest based on a user's historical interaction sequence."],
  // anomaly-detection
  "merged:topic:2d7051c5ee8a": ["异常检测","Anomaly Detection","一种从数据中识别偏离正常模式的异常样本的方法。","A method that identifies anomalous samples deviating from normal patterns in data."],
  // time-series-forecasting
  "sz:topic:203aee8bce31": ["时间序列预测","Time Series Forecasting","一种基于历史时间序列数据预测未来数值的机器学习方法。","A machine learning method that predicts future values based on historical time series data."],
  // agentic-reinforcement-learning
  "merged:topic:08d2cdeb4142": ["智能体强化学习","Agentic Reinforcement Learning","一种将强化学习与智能体架构结合以训练自主决策智能体的方法。","A method that combines reinforcement learning with agent architectures to train autonomous decision-making agents."],
  // multi-agent-systems
  "sz:topic:c909ed7b1ff1": ["多智能体系统","Multi-Agent Systems","一种由多个自主智能体通过交互与协作解决问题的计算系统。","A computational system in which multiple autonomous agents solve problems through interaction and collaboration."],
  // multi-agent-collaboration
  "sz:topic:282aa0333262": ["多智能体协作","Multi-Agent Collaboration","一种研究多个智能体通过分工与协作高效完成复杂任务的方法。","A method that studies how multiple agents efficiently complete complex tasks through division of labor and collaboration."],
  // theory-of-mind
  "review:cloud:58b436bd0398": ["心智理论","Theory of Mind","一种使智能体能够推断其他智能体或人类心理状态的认知建模方法。","A cognitive modeling method that enables agents to infer the mental states of other agents or humans."],
  // trajectory-planning
  "cso35:a686bcb06a00f79f": ["轨迹规划","Trajectory Planning","一种为机器人或智能体规划从起点到目标点的无碰撞运动路径的方法。","A method that plans a collision-free motion path from a starting point to a target point for a robot or agent."],
  // vision-language-action-models
  "sz:topic:c5c2ab2515e6": ["视觉语言动作模型","Vision-Language-Action Models","一种将视觉感知、语言理解与动作决策统一建模的具身智能模型。","An embodied intelligence model that unifies visual perception, language understanding, and action decision-making."],
  // direct-preference-optimization
  "sz:topic:bb643022d078": ["直接偏好优化","Direct Preference Optimization","一种无需显式训练奖励模型即可从人类偏好中直接优化策略的对齐方法。","An alignment method that directly optimizes the policy from human preferences without explicitly training a reward model."],
  // out-of-distribution-detection
  "merged:topic:635c75a55d3d": ["分布外检测","Out-of-Distribution Detection","一种识别输入数据是否偏离训练数据分布的计算机视觉方法。","A computer vision method that identifies whether input data deviates from the training data distribution."],
  // adversarial-robustness
  "sz:topic:082b68c636cf": ["对抗鲁棒性","Adversarial Robustness","一种提升模型在对抗性扰动输入下仍保持正确预测能力的机器学习方法。","A machine learning method that improves a model's ability to maintain correct predictions under adversarially perturbed inputs."],
  // jailbreak-attacks
  "review:cloud:79269c7c0c17": ["越狱攻击","Jailbreak Attacks","一种通过构造特殊提示诱导大语言模型输出有害内容的攻击方法。","An attack method that induces large language models to output harmful content by constructing special prompts."],
  // machine-unlearning
  "sz:topic:47117f7ac4ca": ["机器遗忘","Machine Unlearning","一种使已训练模型移除特定训练数据影响的机器学习方法。","A machine learning method that removes the influence of specific training data from an already trained model."],
  // mechanistic-interpretability
  "merged:topic:b311cae8af91": ["机制可解释性","Mechanistic Interpretability","一种通过逆向工程神经网络内部电路来理解模型推理机制的研究方法。","A research method that reverse-engineers the internal circuits of neural networks to understand their reasoning mechanisms."],
  // uncertainty-quantification
  "sz:topic:75ab9b5c7da3": ["不确定性量化","Uncertainty Quantification","一种对模型预测结果中的不确定性进行估计与度量的机器学习方法。","A machine learning method that estimates and measures the uncertainty in model predictions."],
  // model-compression
  "sz:topic:bd9554fbebf2": ["模型压缩","Model Compression","一种通过剪枝、量化或蒸馏减小模型体积与计算量的方法。","A method that reduces model size and computational cost through pruning, quantization, or distillation."],
  // post-training-quantization
  "merged:topic:dec39010c622": ["训练后量化","Post-Training Quantization","一种在模型训练完成后将其浮点参数转换为低比特整数以压缩模型的方法。","A method that converts floating-point parameters of a trained model to low-bit integers to compress the model."],
  // human-ai-collaboration
  "sz:topic:011023e86951": ["人机协作","Human-AI Collaboration","一种研究人类与人工智能系统协同工作以提升任务效率的方法。","A method that studies how humans and artificial intelligence systems work together to improve task efficiency."],
  // bayesian-optimization
  "merged:topic:90a87629c335": ["贝叶斯优化","Bayesian Optimization","一种基于概率代理模型高效搜索黑盒函数最优解的优化方法。","An optimization method that efficiently searches for the optimum of a black-box function using a probabilistic surrogate model."],
  // meta-learning
  "sz:topic:268d2ed75d6f": ["元学习","Meta-Learning","一种使模型学会如何学习从而快速适应新任务的机器学习方法。","A machine learning method that enables a model to learn how to learn and adapt quickly to new tasks."],
  // gmm
  "sz:topic:48a033433d50": ["高斯混合模型","Gaussian Mixture Model","一种由多个高斯分布加权组合而成的概率模型，曾用于语音识别声学建模。","A probabilistic model composed of a weighted combination of multiple Gaussian distributions, formerly used for acoustic modeling in speech recognition."],
  // knowledge-distillation
  "sz:topic:5a140db718dc": ["知识蒸馏","Knowledge Distillation","一种将大模型的知识迁移到小模型以提升其性能的机器学习方法。","A machine learning method that transfers knowledge from a large model to a smaller model to improve its performance."],
  // sparse-attention
  "sz:topic:77a04a624006": ["稀疏注意力","Sparse Attention","一种通过限制每个token仅关注部分位置以降低注意力计算复杂度的方法。","A method that reduces attention computation complexity by restricting each token to attend only to a subset of positions."],
  // model-editing
  "sz:topic:7bf8e2c07e08": ["模型编辑","Model Editing","一种在不重新训练的情况下修改神经网络模型特定行为或知识的方法。","A method that modifies specific behaviors or knowledge of a neural network model without retraining."],
  // in-context-learning
  "sz:topic:f80a78174e8f": ["上下文学习","In-Context Learning","一种大语言模型仅通过提示中的示例即可学习新任务而无需更新参数的能力。","An ability of large language models to learn new tasks from examples in the prompt without updating parameters."],
  // instruction-tuning
  "sz:topic:db4fbd2fe8e8": ["指令微调","Instruction Tuning","一种使用指令-回答对微调大语言模型以提升其遵循指令能力的方法。","A method that fine-tunes large language models using instruction-response pairs to improve their instruction-following ability."],
  // prompt
  "sz:topic:e35507459c90": ["提示工程","Prompt Engineering","一种通过设计输入提示来引导大语言模型产生期望输出的方法。","A method that guides large language models to produce desired outputs by designing input prompts."],
  // cot
  "sz:topic:56cd05fd1f34": ["思维链","Chain-of-Thought","一种引导大语言模型逐步展示推理过程以提升复杂问题求解能力的提示方法。","A prompting method that guides large language models to display reasoning step by step to improve complex problem-solving ability."],
  // reward-modeling
  "review:cloud:4d668abcfd4a": ["奖励建模","Reward Modeling","一种从人类偏好或反馈中学习奖励函数以指导智能体训练的机器学习方法。","A machine learning method that learns a reward function from human preferences or feedback to guide agent training."],
  // adversarial-training
  "merged:topic:dc4a1e06e385": ["对抗训练","Adversarial Training","一种在训练过程中混入对抗样本以提升模型鲁棒性的机器学习方法。","A machine learning method that incorporates adversarial examples during training to improve model robustness."],
  // preference-optimization
  "sz:topic:370c7af45342": ["偏好优化","Preference Optimization","一种利用人类偏好数据直接优化大语言模型生成策略的对齐方法。","An alignment method that directly optimizes the generation policy of large language models using human preference data."],
  // knowledge-editing
  "merged:topic:89ac4461f22e": ["知识编辑","Knowledge Editing","一种在不重新训练的情况下修改大模型中特定知识的方法。","A method that modifies specific knowledge in a large model without retraining."],
  // multi-task-learning
  "sz:topic:ddab5b29e3f1": ["多任务学习","Multi-Task Learning","一种同时学习多个相关任务并共享表征以提升泛化能力的机器学习方法。","A machine learning method that learns multiple related tasks simultaneously and shares representations to improve generalization."],
  // hmm
  "merged:topic:244b5c74b527": ["隐马尔可夫模型","Hidden Markov Model","一种用隐含状态序列建模观测序列概率分布的统计模型，曾广泛用于语音识别。","A statistical model that models the probability distribution of observation sequences using hidden state sequences, formerly widely used in speech recognition."],
  // low-rank-adaptation
  "sz:topic:cecb3fb03a45": ["低秩适配","Low-Rank Adaptation","一种通过注入低秩矩阵对预训练模型进行参数高效微调的方法。","A parameter-efficient fine-tuning method that injects low-rank matrices into a pre-trained model."],
  // grpo
  "sz:topic:7328b29d35c2": ["组相对策略优化","Group Relative Policy Optimization","一种无需价值函数、以组内相对奖励优化策略的强化学习对齐方法。","A reinforcement learning alignment method that optimizes the policy using group-relative rewards without a value function."],
  // imitation-learning
  "sz:topic:8a154482d422": ["模仿学习","Imitation Learning","一种通过学习专家演示轨迹来训练智能体决策策略的机器学习方法。","A machine learning method that trains an agent's decision policy by learning from expert demonstration trajectories."],
  // curriculum-learning
  "sz:topic:a7f6fb451e93": ["课程学习","Curriculum Learning","一种按照由易到难的顺序组织训练样本以加速模型收敛的机器学习方法。","A machine learning method that organizes training samples from easy to difficult to accelerate model convergence."],
  // neural-networks
  "sz:topic:eeed14fad8af": ["神经网络","Neural Networks","一种由大量互连神经元分层组成、可学习非线性映射的计算模型。","A computational model composed of layers of interconnected neurons that can learn nonlinear mappings."],
  // world-models
  "sz:topic:723351f47d0c": ["世界模型","World Models","一种学习环境动态规律并可在内部模拟中进行规划的智能体模型。","An agent model that learns the dynamics of an environment and can plan within internal simulations."],
  // approximate-nearest-neighbor-search
  "merged:topic:07dd2fea110c": ["近似最近邻搜索","Approximate Nearest Neighbor Search","一种在高维向量空间中高效查找近似最近邻点的检索方法。","A retrieval method that efficiently finds approximate nearest neighbors in a high-dimensional vector space."],

  // Locally written introductions for the first AI branch cards.
  "sz:topic:bb6228bbef15": ["多分类学习","Multiclass Classification","从三个或更多互斥类别中，为每个样本预测一个类别。"],
  "sz:topic:3e449400ecd8": ["回归学习","Regression Learning","学习输入与数值目标之间的关系，用于预测价格、温度等连续量。"],
  "sz:topic:d4e4c7d0c27e": ["多标签学习","Multi-Label Learning","允许一个样本同时属于多个类别，并研究如何利用标签之间的关联进行预测。"],
  "sz:topic:3812db752405": ["有序分类","Ordinal Classification","预测具有自然顺序的类别，例如满意度等级，同时考虑不同等级之间的次序。"],
  "sz:topic:9a16d72a3913": ["弱监督学习","Weakly Supervised Learning","利用不完整、不精确或含有噪声的标注训练模型。"],
  "sz:topic:116b4d856dc4": ["多实例学习","Multiple Instance Learning","将多个实例组成一组，利用组级标签学习预测，适用于单个实例缺少标注的场景。"],
  "sz:topic:84a09438f91e": ["噪声标签学习","Learning with Noisy Labels","研究训练标签存在错误时，如何识别或减轻错误标注对模型的影响。"],
  "merged:topic:315c75fc2f9f": ["部分标签学习","Partial Label Learning","每个样本有一组候选标签，模型需要从中识别真实标签并学习分类。"],
  "merged:topic:691297623738": ["正例无标签学习","Positive-Unlabeled Learning","利用已标注的正例和混合了正负样本的未标注数据训练分类器。"],
  "merged:topic:872caa35a2de": ["长尾学习","Long-Tailed Learning","研究类别样本数量高度不均衡时，如何改善模型对稀有类别的识别。"],
  "ml:C001": ["表格学习","Tabular Learning","面向按行列组织的数据，研究如何建模数值、类别等不同类型的特征及其关系。"],
  "review:v5:ml:binary-classification": ["二分类","Binary Classification","判断样本属于两个类别中的哪一个，例如识别一封邮件是否为垃圾邮件。"],
  "sz:topic:78fb962eeb50": ["逻辑回归","Logistic Regression","将输入特征的线性组合映射为类别概率，常用于二分类。"],
  "merged:topic:f79dc140574f": ["线性回归","Linear Regression","用特征的线性组合描述目标变量的变化，估计特征影响并预测数值。"],
  "merged:topic:75bda4253338": ["岭回归","Ridge Regression","在线性回归中加入系数平方和惩罚，缓解特征相关性强时的估计不稳定问题。"],
  "merged:topic:49dc453707c0": ["核回归","Kernel Regression","利用核函数衡量样本间的相似性，估计输入与连续目标之间的非线性关系。"],
  "merged:topic:3902db0bcf31": ["支持向量回归","Support Vector Regression","在控制模型复杂度的同时拟合连续目标，通常只惩罚超出容许范围的预测误差。"],
  "merged:topic:d262a894f069": ["符号回归","Symbolic Regression","从数据中搜索能描述变量关系的数学表达式，同时确定公式结构和参数。"],
  "merged:topic:28ff58de078a": ["保序回归","Isotonic Regression","在满足单调性约束的条件下拟合数据，常用于校准模型输出的概率。"],
  "sz:topic:5e4f035586e5": ["自训练","Self-Training","模型为未标注样本生成伪标签，再利用选出的样本继续训练。"],
  "review:v6:ml:structured-prediction": ["结构化预测","Structured Prediction","联合预测序列、树或图等具有内部依赖关系的输出。"],
  "sz:topic:87c1cb35c297": ["梯度提升","Gradient Boosting","逐步加入弱学习器，沿损失函数的负梯度方向修正已有模型的预测。"],
  "merged:topic:63d1773be070": ["广义线性模型","Generalized Linear Models","通过连接函数将响应变量的期望与特征的线性组合关联起来，可处理二元、计数等数据。"],
  "merged:topic:ed430dd33141": ["监督对比学习","Supervised Contrastive Learning","利用类别标签构造对比样本，使同类样本的表示更接近、异类样本的表示更易区分。"],
  "merged:topic:777a1cebed24": ["远程监督","Distant Supervision","借助知识库等外部资源自动标注训练数据，减少逐条人工标注的需求。"],
  "sz:topic:645035fc05e7": ["线性判别分析","Linear Discriminant Analysis","寻找能拉开类别差异并减小类内离散程度的线性投影，用于分类与降维。"],
  "review:v10:ml:supervised_anomaly_detection": ["监督异常检测","Supervised Anomaly Detection","利用带有正常和异常标签的样本，学习识别新数据中的异常情况。"],
  "sz:topic:a3292bfe9b69": ["混合监督学习","Mixed Supervision Learning","联合使用不同粒度或可靠程度的标注训练模型，例如同时利用图像级和像素级标签。"],
  "sz:topic:f079018fe1bd": ["朴素贝叶斯","Naive Bayes","在给定类别时假设各特征条件独立，利用贝叶斯定理计算类别概率。"],
  "sz:topic:9949fc4623c5": ["标签传播","Label Propagation","根据样本之间的相似关系，将已标注节点的标签信息传递给未标注节点。"],
  "sz:topic:ddc973cfd709": ["偏好学习","Preference Learning","从比较、排序或选择记录中学习偏好，用于预测不同选项的相对次序。"],
  "merged:topic:d3d6d5b5590c": ["标签分布学习","Label Distribution Learning","用一组权重描述各标签对样本的适用程度，并学习预测完整的标签分布。"],
  "merged:topic:e4fc94bbedeb": ["决策聚焦学习","Decision-Focused Learning","利用下游决策的实际目标训练预测模型，使预测结果有助于做出更优决策。"],
};

type TopicText = {
  id: string;
  nameZh?: string | null;
  nameEn?: string | null;
  descriptionZh?: string | null;
  descriptionEn?: string | null;
  descriptionDetail?: string | null;
};

export function withMapText<T extends TopicText>(topic: T): T {
  const local = copy[topic.id];
  if (!local || local[0] !== topic.nameZh?.trim()) return topic;
  const [, nameEn, descriptionZh, descriptionEn] = local;
  // The detail adapter repeats the Chinese title when the English field is empty.
  const hasEnglish = topic.nameEn?.trim() && topic.nameEn.trim() !== local[0];
  const hasDescription = topic.descriptionDetail?.trim() || topic.descriptionZh?.trim() || topic.descriptionEn?.trim();
  return {
    ...topic,
    ...(!hasEnglish && { nameEn }),
    ...(!hasDescription && { descriptionZh, descriptionEn: descriptionEn ?? "" }),
  };
}
